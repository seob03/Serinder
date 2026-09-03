import pytest

from serinder_agent.models import AgentIntent
from serinder_agent.router import (
    FallbackQuestionRouter,
    LLMQuestionRouter,
    route_question,
)


def test_notice_words_route_to_notice_list():
    assert route_question("현재 공지 전부 알려줘") is AgentIntent.NOTICE_LIST


def test_schedule_words_route_to_planner_list():
    assert route_question("이번 주 시간표와 Todo 보여줘") is AgentIntent.PLANNER_LIST


def test_unrelated_question_is_unsupported():
    assert route_question("강릉 날씨 알려줘") is AgentIntent.UNSUPPORTED


@pytest.mark.asyncio
async def test_llm_router_uses_structured_intent_output():
    class FakeStructuredModel:
        def __init__(self):
            self.messages = None

        async def ainvoke(self, messages):
            self.messages = messages
            return {"intent": AgentIntent.PLANNER_LIST.value}

    model = FakeStructuredModel()
    router = LLMQuestionRouter(model)

    decision = await router.classify("오늘 일정과 Todo를 확인해줘")

    assert decision.intent is AgentIntent.PLANNER_LIST
    assert decision.source == "llm"
    assert model.messages


@pytest.mark.asyncio
async def test_llm_router_preserves_tool_candidates_and_mutation_operation():
    class FakeStructuredModel:
        async def ainvoke(self, messages):
            return {
                "intent": "todo_delete",
                "toolCandidates": ["todo_mutation"],
                "operation": "delete",
                "slots": {"itemId": "todo-1"},
            }

    plan = await LLMQuestionRouter(FakeStructuredModel()).plan("todo-1 삭제해줘")

    assert plan.intent is AgentIntent.TODO_DELETE
    assert plan.tool_candidates == ["todo_mutation"]
    assert plan.operation.value == "delete"


@pytest.mark.asyncio
async def test_llm_router_falls_back_when_model_fails():
    class BrokenModel:
        async def ainvoke(self, messages):
            raise RuntimeError("provider unavailable")

    decision = await LLMQuestionRouter(BrokenModel()).classify("공지 알려줘")

    assert decision.intent is AgentIntent.NOTICE_LIST
    assert decision.source == "fallback"


@pytest.mark.asyncio
async def test_fallback_router_is_available_without_llm_key():
    decision = await FallbackQuestionRouter().classify("현재 공지 알려줘")

    assert decision.intent is AgentIntent.NOTICE_LIST
    assert decision.source == "fallback"
