import pytest
from app.llm.base import LLMMessage, LLMRequest
from app.llm.mock import MockLLMProvider


@pytest.mark.asyncio
async def test_mock_provider_replays_script_then_default() -> None:
    provider = MockLLMProvider(script=['{"ok": true}'], default="{}")
    first = await provider.complete(
        LLMRequest(messages=[LLMMessage(role="user", content="hi")], model="mock-fast")
    )
    second = await provider.complete(
        LLMRequest(messages=[LLMMessage(role="user", content="again")], temperature=0.1)
    )
    assert first.content == '{"ok": true}'
    assert first.model == "mock-fast"
    assert second.content == "{}"
    assert len(provider.calls) == 2
