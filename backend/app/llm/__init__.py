"""LLM provider boundary. GigaChat is a later adapter behind ``LLMProvider``."""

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
]
