from datetime import datetime

from langchain_core.messages import AIMessage, ToolMessage

from serinder_agent.date_range import SEOUL
from serinder_agent.models import AgentIntent
from serinder_agent.router_impl import (
    LLMQuestionRouter,
    _router_context_messages,
    _router_system_message,
)


def test_router_prompt_contains_positive_and_negative_few_shot_examples():
    prompt = _router_system_message(datetime(2026, 9, 6, 9, 0, tzinfo=SEOUL))

    assert "이번 주 시간표와 Todo 보여줘" in prompt
    assert "todoQuery=null" in prompt
    assert "내일 오전 10시에 회의 준비 일정 추가해줘" in prompt
    assert '"operation":"create"' in prompt
    assert "미배치" in prompt and "schedule_analysis" in prompt


def test_router_context_downgrades_persisted_tool_messages_to_safe_text():
    messages = _router_context_messages([
        {"role": "human", "content": "이번 주 일정 보여줘"},
        {"role": "ai", "content": "일정 2개를 찾았어요."},
        {"role": "tool", "name": "planner_query", "id": "tool-1", "content": '{"scheduled": []}'},
    ])

    assert not any(isinstance(message, ToolMessage) for message in messages)
    assert any(isinstance(message, AIMessage) and "planner_query" in message.content for message in messages)


async def test_router_normalizes_notice_query_alias_without_reparsing_question():
    class FakeModel:
        async def ainvoke(self, messages):
            return {
                "intent": AgentIntent.NOTICE_SEARCH.value,
                "toolCandidates": ["academic_search"],
                "slots": {"noticeQuery": "폭력예방교육"},
            }

    plan = await LLMQuestionRouter(FakeModel()).plan("공지 내용 알려줘")

    assert plan.slots["query"] == "폭력예방교육"
    assert "noticeQuery" not in plan.slots
