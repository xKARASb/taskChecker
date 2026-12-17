"""Scripted provider for tests and CI. No network."""

from collections import deque

from app.llm.base import LLMProvider, LLMRequest, LLMResponse


class MockLLMProvider(LLMProvider):
    """Replay scripted completions.

    ``script`` is consumed in order, one string per ``complete`` call.
    When it is exhausted (or was omitted), ``default`` is returned.
    Every request is appended to ``calls`` so tests can assert prompts.
    """

    def __init__(self, script: list[str] | None = None, default: str = "{}") -> None:
        self._script: deque[str] = deque(script or [])
        self._default = default
        self.calls: list[LLMRequest] = []

    async def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        content = self._script.popleft() if self._script else self._default
        return LLMResponse(content=content, model=request.model or "mock")
