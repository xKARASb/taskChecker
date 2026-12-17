"""Choose a real GigaChat provider or the in-process mock."""

from app.config import Settings, get_settings
from app.llm.base import LLMProvider
from app.llm.gigachat import GigaChatProvider
from app.llm.mock import MockLLMProvider


def create_llm_provider(settings: Settings | None = None) -> LLMProvider:
    """GigaChat when ``GIGACHAT_CREDENTIALS`` is set, otherwise ``MockLLMProvider``.

    The returned object is new each call. Reuse a ``GigaChatProvider`` so its
    OAuth token cache is shared across grading requests.
    """
    resolved = settings if settings is not None else get_settings()
    if resolved.gigachat_credentials.strip():
        return GigaChatProvider(resolved)
    return MockLLMProvider()
