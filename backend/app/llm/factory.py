"""Choose a real GigaChat provider or the in-process mock."""

from app.config import Settings, get_settings
from app.llm.base import LLMProvider
from app.llm.gigachat import GigaChatProvider
from app.llm.mock import MockLLMProvider

_shared: LLMProvider | None = None


def create_llm_provider(settings: Settings | None = None) -> LLMProvider:
    """GigaChat when ``GIGACHAT_CREDENTIALS`` is set, otherwise ``MockLLMProvider``.

    The returned object is new each call. Reuse one provider via
    ``shared_llm_provider`` so the OAuth token cache is shared across grading.
    """
    resolved = settings if settings is not None else get_settings()
    if resolved.gigachat_credentials.strip():
        return GigaChatProvider(resolved)
    return MockLLMProvider()


def shared_llm_provider() -> LLMProvider:
    """Process-wide provider. GigaChat when credentials are set, otherwise a mock."""

    global _shared
    if _shared is None:
        _shared = create_llm_provider()
    return _shared


def set_shared_llm_provider(provider: LLMProvider | None) -> None:
    """Replace the shared provider. Tests pass a scripted mock, or None to reset."""

    global _shared
    _shared = provider
