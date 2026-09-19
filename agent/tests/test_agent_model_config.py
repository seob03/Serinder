import langchain_openai

from serinder_agent.config import Settings
from serinder_agent.router import create_question_router


def test_agent_router_uses_separate_valid_model_setting(monkeypatch):
    captured: dict[str, object] = {}

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def with_structured_output(self, *args, **kwargs):
            captured["structuredOutputKwargs"] = kwargs
            return object()

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", FakeChatOpenAI)
    settings = Settings(_env_file=None, openai_api_key="test-key")

    create_question_router(settings)

    assert settings.openai_agent_model == "gpt-5.6-luna"
    assert captured["model"] == "gpt-5.6-luna"
    assert captured["reasoning_effort"] == "none"
    assert "use_responses_api" not in captured
    assert "temperature" not in captured
    assert captured["structuredOutputKwargs"] == {"method": "function_calling"}
