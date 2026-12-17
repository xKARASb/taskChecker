import hashlib
import json
import random
import ssl
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest
import respx
from app.config import Settings, get_settings
from app.llm.base import (
    LLMError,
    LLMMessage,
    LLMNetworkError,
    LLMRateLimitError,
    LLMRequest,
    LLMTimeoutError,
    ModelRole,
)
from app.llm.factory import create_llm_provider
from app.llm.gigachat import BUNDLED_CA_BUNDLE, GigaChatProvider, parse_retry_after
from app.llm.mock import MockLLMProvider

AUTH = "https://auth.example/oauth"
CHAT = "https://api.example/v1/chat/completions"
SECRET = "auth-key"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "gigachat_credentials": SECRET,
        "gigachat_scope": "GIGACHAT_API_PERS",
        "gigachat_model_fast": "fast-model",
        "gigachat_model_strong": "strong-model",
        "gigachat_auth_url": AUTH,
        "gigachat_base_url": "https://api.example/v1",
        "gigachat_ssl_verify": "true",
        "gigachat_timeout_seconds": 5.0,
        "gigachat_max_retries": 2,
        "gigachat_retry_base_seconds": 1.0,
        "gigachat_retry_max_seconds": 8.0,
        "gigachat_token_skew_seconds": 60.0,
    }
    values.update(overrides)
    return Settings(**values)


def _token(token: str = "tok", expires_at: int | float | None = 9_000_000_000) -> httpx.Response:
    payload: dict[str, object] = {"access_token": token}
    if expires_at is not None:
        payload["expires_at"] = expires_at
    return httpx.Response(200, json=payload)


def _chat(content: str = "ok", model: str = "strong-model:1") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"message": {"role": "assistant", "content": content}}],
        },
    )


def _request(**overrides: object) -> LLMRequest:
    values: dict[str, object] = {
        "messages": [LLMMessage(role="user", content="Привет")],
        "temperature": 0.1,
    }
    values.update(overrides)
    return LLMRequest(**values)


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _sleep_log() -> tuple[list[float], object]:
    delays: list[float] = []

    async def sleep(seconds: float) -> None:
        delays.append(seconds)

    return delays, sleep


def test_parse_retry_after_seconds_and_http_date() -> None:
    assert parse_retry_after("2.5", now=100.0) == 2.5
    assert parse_retry_after("0", now=100.0) == 0.0
    assert parse_retry_after(None, now=100.0) is None
    assert parse_retry_after("nope", now=100.0) is None
    stamp = datetime.fromtimestamp(150, tz=UTC)
    assert parse_retry_after(format_datetime(stamp, usegmt=True), now=100.0) == pytest.approx(50.0)


def test_ssl_verify_accepts_bool_and_ca_path() -> None:
    assert GigaChatProvider(_settings(gigachat_ssl_verify="false")).ssl_verify is False
    verified = GigaChatProvider(_settings(gigachat_ssl_verify="true")).ssl_verify
    assert isinstance(verified, ssl.SSLContext)
    path = "/etc/ssl/certs/custom-ca.pem"
    assert GigaChatProvider(_settings(gigachat_ssl_verify=path)).ssl_verify == path


def test_default_ca_bundle_is_the_mincifry_root() -> None:
    provider = GigaChatProvider(
        _settings(gigachat_ssl_verify="app/certs/russian-trusted-root-ca.pem")
    )
    resolved = Path(str(provider.ssl_verify))
    assert resolved == BUNDLED_CA_BUNDLE.resolve()
    pem = resolved.read_text()
    start = pem.index("-----BEGIN CERTIFICATE-----")
    end = pem.index("-----END CERTIFICATE-----") + len("-----END CERTIFICATE-----")
    der = ssl.PEM_cert_to_DER_cert(pem[start:end] + "\n")
    digest = hashlib.sha256(der).hexdigest()
    assert digest == "d26d2d0231b7c39f92cc738512ba54103519e4405d68b5bd703e9788ca8ecf31"


def test_empty_credentials_are_rejected() -> None:
    with pytest.raises(ValueError, match="GIGACHAT_CREDENTIALS"):
        GigaChatProvider(_settings(gigachat_credentials="  "))


def test_factory_uses_mock_without_credentials_and_gigachat_with_them() -> None:
    from app.llm import GigaChatProvider as ExportedProvider
    from app.llm import create_llm_provider as exported_factory

    mock = exported_factory(_settings(gigachat_credentials=""))
    live = create_llm_provider(_settings())
    assert isinstance(mock, MockLLMProvider)
    assert isinstance(live, ExportedProvider)


def test_factory_reads_settings_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIGACHAT_CREDENTIALS", "")
    get_settings.cache_clear()
    assert isinstance(create_llm_provider(), MockLLMProvider)
    monkeypatch.setenv("GIGACHAT_CREDENTIALS", "from-env")
    get_settings.cache_clear()
    provider = create_llm_provider()
    assert isinstance(provider, GigaChatProvider)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_complete_fetches_token_and_sends_temperature_and_role() -> None:
    delays, sleep = _sleep_log()
    provider = GigaChatProvider(
        _settings(gigachat_credentials="  Basic already-encoded  "),
        sleep=sleep,
        clock=Clock(1_000),
    )
    with respx.mock() as router:
        token_route = router.post(AUTH).mock(return_value=_token("access-1", expires_at=5_000))
        chat_route = router.post(CHAT).mock(return_value=_chat("готово", model="fast-model:9"))
        async with provider:
            response = await provider.complete(
                _request(model=ModelRole.FAST.value, temperature=0.0)
            )
    assert response.content == "готово"
    assert response.model == "fast-model:9"
    assert delays == []
    sent = token_route.calls.last.request
    assert sent.headers["Authorization"] == "Basic already-encoded"
    assert sent.headers["RqUID"]
    assert "already-encoded" not in str(sent.url)
    assert "scope=GIGACHAT_API_PERS" in sent.content.decode()
    body = json.loads(chat_route.calls.last.request.content)
    assert body["model"] == "fast-model"
    assert body["temperature"] == 0.0
    assert body["messages"] == [{"role": "user", "content": "Привет"}]
    assert chat_route.calls.last.request.headers["Authorization"] == "Bearer access-1"


@pytest.mark.asyncio
async def test_model_routing_default_strong_explicit_id_and_custom_scope() -> None:
    provider = GigaChatProvider(
        _settings(gigachat_scope="GIGACHAT_API_CORP"),
        clock=Clock(1_000),
    )
    assert provider.model_for_role(ModelRole.FAST) == "fast-model"
    assert provider.model_for_role(ModelRole.STRONG) == "strong-model"
    with respx.mock() as router:
        token_route = router.post(AUTH).mock(return_value=_token())
        chat_route = router.post(CHAT).mock(return_value=_chat())
        async with provider:
            await provider.complete(_request())
            await provider.complete(_request(model="GigaChat-2-Max", temperature=0.2))
    first, second = (json.loads(call.request.content) for call in chat_route.calls)
    assert first["model"] == "strong-model"
    assert first["temperature"] == 0.1
    assert second["model"] == "GigaChat-2-Max"
    assert second["temperature"] == 0.2
    assert token_route.calls.last.request.content.decode() == "scope=GIGACHAT_API_CORP"


@pytest.mark.asyncio
async def test_token_is_cached_then_refreshed_before_expiry() -> None:
    clock = Clock(1_000.0)
    delays, sleep = _sleep_log()
    provider = GigaChatProvider(
        _settings(gigachat_token_skew_seconds=60),
        clock=clock,
        sleep=sleep,
    )
    with respx.mock() as router:
        token_route = router.post(AUTH).mock(
            side_effect=[_token("first", expires_at=1_100), _token("second", expires_at=9_000)]
        )
        chat_route = router.post(CHAT).mock(return_value=_chat())
        async with provider:
            await provider.complete(_request())
            clock.now = 1_030.0
            await provider.complete(_request())
            clock.now = 1_050.0
            await provider.complete(_request())
    assert token_route.call_count == 2
    bearers = [call.request.headers["Authorization"] for call in chat_route.calls]
    assert bearers == ["Bearer first", "Bearer first", "Bearer second"]
    assert delays == []


@pytest.mark.asyncio
async def test_expires_at_milliseconds_and_missing_ttl() -> None:
    # Millisecond timestamps are the 13-digit values GigaChat has returned.
    clock = Clock(1_700_000_000.0)
    provider = GigaChatProvider(_settings(), clock=clock)
    with respx.mock() as router:
        token_route = router.post(AUTH).mock(
            side_effect=[
                _token("ms", expires_at=1_700_000_100_000),
                _token("fallback", expires_at=None),
            ]
        )
        router.post(CHAT).mock(return_value=_chat())
        async with provider:
            await provider.complete(_request())
            clock.now = 1_700_000_030.0
            await provider.complete(_request())
            clock.now = 1_700_000_050.0
            await provider.complete(_request())
            clock.now = 1_700_000_050.0 + (30 * 60) - 61
            await provider.complete(_request())
    assert token_route.call_count == 2


@pytest.mark.asyncio
async def test_retry_after_on_429_then_success() -> None:
    delays, sleep = _sleep_log()
    provider = GigaChatProvider(_settings(gigachat_max_retries=2), sleep=sleep, clock=Clock(100))
    with respx.mock() as router:
        router.post(AUTH).mock(return_value=_token())
        router.post(CHAT).mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "2.5"}, json={"message": "slow"}),
                _chat("after-wait"),
            ]
        )
        async with provider:
            response = await provider.complete(_request())
    assert response.content == "after-wait"
    assert delays == [2.5]


@pytest.mark.asyncio
async def test_exhausted_429_raises_rate_limit_with_retry_after() -> None:
    delays, sleep = _sleep_log()
    provider = GigaChatProvider(_settings(gigachat_max_retries=1), sleep=sleep, clock=Clock(100))
    with respx.mock() as router:
        router.post(AUTH).mock(return_value=_token())
        router.post(CHAT).mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "1"}, json={"message": "slow"}),
                httpx.Response(429, headers={"Retry-After": "4"}, json={"message": "slow"}),
            ]
        )
        async with provider:
            with pytest.raises(LLMRateLimitError) as caught:
                await provider.complete(_request())
    assert caught.value.retry_after_seconds == 4.0
    assert delays == [1.0]
    assert SECRET not in str(caught.value)


@pytest.mark.asyncio
async def test_5xx_uses_retry_after_and_jitter_when_absent() -> None:
    rng = random.Random(1)
    expected = random.Random(1).uniform(0.0, 2.0)
    delays, sleep = _sleep_log()
    provider = GigaChatProvider(
        _settings(gigachat_max_retries=2, gigachat_retry_base_seconds=1.0),
        sleep=sleep,
        clock=Clock(100),
        rng=rng,
    )
    with respx.mock() as router:
        router.post(AUTH).mock(return_value=_token())
        router.post(CHAT).mock(
            side_effect=[
                httpx.Response(503, headers={"Retry-After": "3"}),
                httpx.Response(500),
                _chat("recovered"),
            ]
        )
        async with provider:
            response = await provider.complete(_request())
    assert response.content == "recovered"
    assert delays[0] == 3.0
    assert delays[1] == pytest.approx(expected)


@pytest.mark.asyncio
async def test_timeout_and_network_errors_backoff_then_raise() -> None:
    delays, sleep = _sleep_log()
    provider = GigaChatProvider(
        _settings(gigachat_max_retries=1, gigachat_retry_base_seconds=0.0),
        sleep=sleep,
    )
    with respx.mock() as router:
        router.post(AUTH).mock(return_value=_token())
        router.post(CHAT).mock(side_effect=httpx.ReadTimeout("timed out"))
        async with provider:
            with pytest.raises(LLMTimeoutError):
                await provider.complete(_request())
    assert delays == [0.0]

    delays.clear()
    provider = GigaChatProvider(
        _settings(gigachat_max_retries=0),
        sleep=sleep,
    )
    with respx.mock() as router:
        router.post(AUTH).mock(return_value=_token())
        router.post(CHAT).mock(side_effect=httpx.ConnectError("down"))
        async with provider:
            with pytest.raises(LLMNetworkError, match="down") as caught:
                await provider.complete(_request())
    assert SECRET not in str(caught.value)
    assert delays == []


@pytest.mark.asyncio
async def test_chat_401_refreshes_the_token_once() -> None:
    provider = GigaChatProvider(_settings(), clock=Clock(1_000))
    with respx.mock() as router:
        token_route = router.post(AUTH).mock(
            side_effect=[_token("stale", expires_at=9_000), _token("fresh", expires_at=9_000)]
        )
        chat_route = router.post(CHAT).mock(
            side_effect=[httpx.Response(401, json={"message": "Unauthorized"}), _chat("ok")]
        )
        async with provider:
            response = await provider.complete(_request())
    assert response.content == "ok"
    assert token_route.call_count == 2
    assert [call.request.headers["Authorization"] for call in chat_route.calls] == [
        "Bearer stale",
        "Bearer fresh",
    ]


@pytest.mark.asyncio
async def test_other_4xx_is_not_retried_and_hides_the_secret() -> None:
    delays, sleep = _sleep_log()
    provider = GigaChatProvider(_settings(), sleep=sleep)
    with respx.mock() as router:
        router.post(AUTH).mock(return_value=_token())
        chat_route = router.post(CHAT).mock(return_value=httpx.Response(422, text="Invalid params"))
        async with provider:
            with pytest.raises(LLMError, match="HTTP 422") as caught:
                await provider.complete(_request())
    assert chat_route.call_count == 1
    assert delays == []
    assert SECRET not in str(caught.value)


@pytest.mark.asyncio
async def test_json_schema_is_sent_as_response_format() -> None:
    provider = GigaChatProvider(_settings())
    schema = {
        "type": "object",
        "properties": {"score": {"type": "number"}},
        "required": ["score"],
    }
    with respx.mock() as router:
        router.post(AUTH).mock(return_value=_token())
        chat_route = router.post(CHAT).mock(return_value=_chat("{}"))
        async with provider:
            await provider.complete(_request(json_schema=schema))
    body = json.loads(chat_route.calls.last.request.content)
    assert body["response_format"] == {"type": "json_schema", "schema": schema, "strict": True}


@pytest.mark.asyncio
async def test_oauth_failure_does_not_include_the_secret() -> None:
    provider = GigaChatProvider(_settings(gigachat_max_retries=0))
    with respx.mock() as router:
        token_route = router.post(AUTH).mock(
            return_value=httpx.Response(401, json={"message": "bad key"})
        )
        async with provider:
            with pytest.raises(LLMError, match="HTTP 401") as caught:
                await provider.complete(_request())
    assert SECRET not in str(caught.value)
    assert token_route.call_count == 1
