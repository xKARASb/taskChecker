"""Provider-agnostic chat completion types.

Grading stages call ``LLMProvider.complete`` and validate the string ``content``
with the Pydantic models in ``app.grading.contracts``. A later structured-output
helper (not this package yet) owns parse retries and the ``needs_manual_review``
fallback. This module stays free of GigaChat and of grading types.
"""

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class ModelRole(StrEnum):
    """Which configured model a stage should use. Resolve with ``Settings.model_name``."""

    FAST = "fast"
    STRONG = "strong"


class LLMMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMRequest(BaseModel):
    """One completion.

    Grading calls keep ``temperature`` in ``0.0``–``0.2``. ``json_schema`` is a hint
    for providers that can constrain output; callers still validate ``content`` themselves.
    """

    messages: list[LLMMessage]
    model: str | None = None
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    json_schema: dict[str, Any] | None = None


class LLMResponse(BaseModel):
    content: str
    model: str


class LLMError(Exception):
    """Transport or provider failure. Callers may retry with backoff."""


class LLMRateLimitError(LLMError):
    def __init__(self, message: str = "rate limited", *, retry_after_seconds: float | None = None):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class LLMTimeoutError(LLMError):
    """The provider did not answer in time."""


class LLMNetworkError(LLMError):
    """DNS, connection, or other network failure."""


class LLMProvider(ABC):
    """Swap-in language model. Implementations must be safe to share across requests."""

    @abstractmethod
    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Return model text. Raise ``LLMError`` subclasses on transport failure."""
