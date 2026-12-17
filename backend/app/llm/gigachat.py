"""GigaChat chat completions behind ``LLMProvider``.

OAuth uses the authorization key in ``GIGACHAT_CREDENTIALS`` (sent as
``Authorization: Basic ...``, never logged). Access tokens are cached and
refreshed shortly before ``expires_at``. Chat calls go to
``{GIGACHAT_BASE_URL}/chat/completions``.

Transient failures (429, 5xx, timeouts, network errors) retry with exponential
backoff and full jitter. A ``Retry-After`` header replaces that delay.
"""

from __future__ import annotations

import asyncio
import random
import ssl
import time
import uuid
from collections.abc import Awaitable, Callable
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import certifi
import httpx

from app.config import Settings, get_settings
from app.llm.base import (
    LLMError,
    LLMMessage,
    LLMNetworkError,
    LLMProvider,
    LLMRateLimitError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
    ModelRole,
)

# Documented access-token lifetime when the token response omits expires_at.
_DEFAULT_TOKEN_TTL_SECONDS = 30 * 60
# Unix timestamps above this are milliseconds (GigaChat has used both units).
_MILLISECOND_THRESHOLD = 10_000_000_000

# Shipped copy of the Russian Trusted Root CA (НУЦ Минцифры), from gu-st.ru.
BUNDLED_CA_BUNDLE = (
    Path(__file__).resolve().parents[1] / "certs" / "russian-trusted-root-ca.pem"
)
# Default ``GIGACHAT_SSL_VERIFY`` value. Resolved from the cwd, the backend
# directory, or this package so it works in Docker and a local checkout.
DEFAULT_CA_BUNDLE = "app/certs/russian-trusted-root-ca.pem"


def _ssl_verify(value: bool | str) -> bool | str | ssl.SSLContext:
    """httpx ``verify`` value.

    ``false`` disables verification. ``true`` keeps the default trust store and
    adds the bundled Минцифры root. A path uses that CA file (the default is
    the bundled root). Relative paths are resolved against the working directory,
    the backend directory, and this package.
    """
    if isinstance(value, bool):
        return _trust_store_with_bundled_root() if value else False
    text = value.strip()
    lowered = text.lower()
    if lowered in {"1", "true", "yes", "on"}:
        return _trust_store_with_bundled_root()
    if lowered in {"0", "false", "no", "off"}:
        return False
    if not text or lowered == "bundled":
        return str(BUNDLED_CA_BUNDLE)
    return str(_resolve_ca_path(text))


def _trust_store_with_bundled_root() -> ssl.SSLContext:
    context = ssl.create_default_context(cafile=certifi.where())
    if BUNDLED_CA_BUNDLE.is_file():
        context.load_verify_locations(cafile=str(BUNDLED_CA_BUNDLE))
    return context


def _resolve_ca_path(text: str) -> Path:
    path = Path(text)
    if path.is_file():
        return path.resolve()
    backend_root = Path(__file__).resolve().parents[2]
    candidates = [
        Path.cwd() / path,
        backend_root / path,
        backend_root.parent / path,
    ]
    if path.name == BUNDLED_CA_BUNDLE.name:
        candidates.append(BUNDLED_CA_BUNDLE)
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return path


def parse_retry_after(value: str | None, *, now: float) -> float | None:
    """Seconds to wait from a ``Retry-After`` header (delta-seconds or HTTP-date)."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if parsed is None:
        return None
    return max(0.0, parsed.timestamp() - now)


def _expires_at_seconds(value: int | float) -> float:
    if value > _MILLISECOND_THRESHOLD:
        return float(value) / 1000.0
    return float(value)


def _authorization_header(credentials: str) -> str:
    key = credentials.strip()
    if key.lower().startswith("basic "):
        return key
    return f"Basic {key}"


class GigaChatProvider(LLMProvider):
    """Async GigaChat adapter. Share one instance so the token cache is reused."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        default_role: ModelRole = ModelRole.STRONG,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._settings = settings if settings is not None else get_settings()
        credentials = self._settings.gigachat_credentials.strip()
        if not credentials:
            raise ValueError("GIGACHAT_CREDENTIALS is empty")
        self._credentials = credentials
        self._scope = self._settings.gigachat_scope
        self._auth_url = self._settings.gigachat_auth_url
        self._base_url = self._settings.gigachat_base_url.rstrip("/")
        self._verify = _ssl_verify(self._settings.gigachat_ssl_verify)
        self._timeout = self._settings.gigachat_timeout_seconds
        self._max_retries = self._settings.gigachat_max_retries
        self._retry_base = self._settings.gigachat_retry_base_seconds
        self._retry_max = self._settings.gigachat_retry_max_seconds
        self._skew = self._settings.gigachat_token_skew_seconds
        self._default_role = default_role
        self._clock = clock or _wall_clock
        self._sleep = sleep or asyncio.sleep
        self._rng = rng or random.Random()
        self._client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()
        self._token: str | None = None
        self._token_expires_at: float = 0.0

    @property
    def ssl_verify(self) -> bool | str | ssl.SSLContext:
        return self._verify

    def model_for_role(self, role: ModelRole) -> str:
        """GigaChat model id configured for ``role`` (``GIGACHAT_MODEL_FAST`` / ``STRONG``)."""
        return self._settings.model_name(role)

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def __aenter__(self) -> GigaChatProvider:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def complete(self, request: LLMRequest) -> LLMResponse:
        model = self._resolve_model(request)
        body = _chat_body(request, model)
        token = await self._get_token()
        response = await self._authorized_chat(body, token)
        if response.status_code == 401:
            await self._invalidate_if_current(token)
            token = await self._get_token()
            response = await self._authorized_chat(body, token)
        if response.status_code >= 400:
            raise LLMError(f"GigaChat HTTP {response.status_code}")
        return _parse_chat(response, fallback_model=model)

    def _resolve_model(self, request: LLMRequest) -> str:
        if request.model is None:
            return self.model_for_role(self._default_role)
        try:
            role = ModelRole(request.model)
        except ValueError:
            return request.model
        return self.model_for_role(role)

    async def _authorized_chat(self, body: dict[str, Any], token: str) -> httpx.Response:
        return await self._send(
            "POST",
            f"{self._base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json=body,
        )

    async def _get_token(self) -> str:
        async with self._lock:
            now = self._clock()
            if self._token is not None and now < self._token_expires_at - self._skew:
                return self._token
            token, expires_at = await self._fetch_token()
            self._token = token
            self._token_expires_at = expires_at
            return token

    async def _invalidate_if_current(self, token: str) -> None:
        async with self._lock:
            if self._token == token:
                self._token = None
                self._token_expires_at = 0.0

    async def _fetch_token(self) -> tuple[str, float]:
        response = await self._send(
            "POST",
            self._auth_url,
            headers={
                "Authorization": _authorization_header(self._credentials),
                "RqUID": str(uuid.uuid4()),
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            data={"scope": self._scope},
        )
        if response.status_code >= 400:
            raise LLMError(f"GigaChat HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise LLMError("GigaChat token response was not JSON") from exc
        access = payload.get("access_token")
        if not isinstance(access, str) or not access:
            raise LLMError("GigaChat token response has no access_token")
        raw_expiry = payload.get("expires_at")
        if isinstance(raw_expiry, int | float) and not isinstance(raw_expiry, bool):
            expires_at = _expires_at_seconds(raw_expiry)
        else:
            expires_at = self._clock() + _DEFAULT_TOKEN_TTL_SECONDS
        return access, expires_at

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        client = self._ensure_client()
        last_error: LLMError | None = None
        for attempt in range(self._max_retries + 1):
            retry_after: float | None = None
            try:
                response = await client.request(method, url, **kwargs)
            except httpx.TimeoutException as exc:
                last_error = LLMTimeoutError("GigaChat request timed out")
                last_error.__cause__ = exc
            except httpx.RequestError as exc:
                detail = str(exc).split("\n", 1)[0][:200]
                last_error = LLMNetworkError(f"GigaChat network error: {detail}")
                last_error.__cause__ = exc
            else:
                if response.status_code != 429 and response.status_code < 500:
                    return response
                retry_after = parse_retry_after(
                    response.headers.get("Retry-After"),
                    now=self._clock(),
                )
                if response.status_code == 429:
                    last_error = LLMRateLimitError(
                        "GigaChat rate limited",
                        retry_after_seconds=retry_after,
                    )
                else:
                    last_error = LLMNetworkError(f"GigaChat HTTP {response.status_code}")
            if attempt >= self._max_retries:
                assert last_error is not None
                raise last_error
            delay = retry_after if retry_after is not None else self._backoff(attempt)
            await self._sleep(delay)
        raise last_error or LLMError("GigaChat request failed")

    def _backoff(self, attempt: int) -> float:
        ceiling = min(self._retry_max, self._retry_base * (2**attempt))
        if ceiling <= 0:
            return 0.0
        return self._rng.uniform(0.0, ceiling)

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=self._timeout, verify=self._verify)
        return self._client


def _wall_clock() -> float:
    return time.time()


def _chat_body(request: LLMRequest, model: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "messages": [_message(item) for item in request.messages],
        "temperature": request.temperature,
        "stream": False,
    }
    if request.json_schema is not None:
        schema = request.json_schema
        required = schema.get("required") if isinstance(schema, dict) else None
        response_format: dict[str, Any] = {"type": "json_schema", "schema": schema}
        if isinstance(required, list) and required:
            response_format["strict"] = True
        body["response_format"] = response_format
    return body


def _message(item: LLMMessage) -> dict[str, str]:
    return {"role": item.role, "content": item.content}


def _parse_chat(response: httpx.Response, *, fallback_model: str) -> LLMResponse:
    try:
        payload = response.json()
    except ValueError as exc:
        raise LLMError("GigaChat chat response was not JSON") from exc
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMError("GigaChat chat response has no choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise LLMError("GigaChat chat response has no message")
    content = message.get("content")
    if content is None:
        content = ""
    if not isinstance(content, str):
        raise LLMError("GigaChat chat response content is not a string")
    model = payload.get("model")
    if not isinstance(model, str) or not model:
        model = fallback_model
    return LLMResponse(content=content, model=model)
