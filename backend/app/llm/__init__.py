"""LLM provider boundary. ``create_llm_provider`` picks GigaChat or the mock.

``GigaChatProvider`` and ``create_llm_provider`` are imported lazily so
``app.config`` can load ``ModelRole`` from ``app.llm.base`` without a cycle.
"""

from typing import Any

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
from app.llm.mock import MockLLMProvider
from app.llm.structured import (
    DEFAULT_RETRIES,
    DEFAULT_TEMPERATURE,
    INJECTION_SAFETY_PREAMBLE,
    StructuredResult,
    complete_structured,
)

__all__ = [
    "DEFAULT_RETRIES",
    "DEFAULT_TEMPERATURE",
    "GigaChatProvider",
    "INJECTION_SAFETY_PREAMBLE",
    "LLMError",
    "LLMMessage",
    "LLMNetworkError",
    "LLMProvider",
    "LLMRateLimitError",
    "LLMRequest",
    "LLMResponse",
    "LLMTimeoutError",
    "MockLLMProvider",
    "ModelRole",
    "StructuredResult",
    "complete_structured",
    "create_llm_provider",
]


def __getattr__(name: str) -> Any:
    if name == "GigaChatProvider":
        from app.llm.gigachat import GigaChatProvider

        return GigaChatProvider
    if name == "create_llm_provider":
        from app.llm.factory import create_llm_provider

        return create_llm_provider
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
