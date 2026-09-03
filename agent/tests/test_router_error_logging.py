import pytest

from serinder_agent.router import LLMQuestionRouter


@pytest.mark.asyncio
async def test_llm_router_logs_provider_reason_when_model_fails(caplog):
    class BrokenModel:
        async def ainvoke(self, messages):
            raise RuntimeError("provider rejected model gpt-5.6-luna")

    with caplog.at_level("WARNING", logger="serinder_agent.router_impl"):
        await LLMQuestionRouter(BrokenModel()).classify("공지 알려줘")

    assert "RuntimeError" in caplog.text
    assert "provider rejected model gpt-5.6-luna" in caplog.text
