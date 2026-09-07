from datetime import datetime

from langchain_core.messages import AIMessage, ToolMessage

from serinder_agent.date_range import SEOUL
from serinder_agent.models import AgentIntent
from serinder_agent.router_impl import (
    LLMQuestionRouter,
    fallback_intent_plan,
    _router_context_messages,
    _router_system_message,
)
from serinder_agent.backend_client import BackendClient
from serinder_agent.tools import create_agent_tools


def test_router_prompt_contains_positive_and_negative_few_shot_examples():
    prompt = _router_system_message(datetime(2026, 9, 6, 9, 0, tzinfo=SEOUL))

    assert "이번 주 시간표와 Todo 보여줘" in prompt
    assert "todoQuery=null" in prompt
    assert "내일 오전 10시에 회의 준비 일정 추가해줘" in prompt
    assert '"operation":"create"' in prompt
    assert "미배치" in prompt and "schedule_analysis" in prompt


def test_router_prompt_distinguishes_due_date_from_schedule_placement():
    prompt = _router_system_message(datetime(2026, 9, 6, 9, 0, tzinfo=SEOUL))

    assert "Todo 마감일" in prompt
    assert "시간표 배치 날짜" in prompt
    assert "과제 복습 마감일을 9월 8일로 바꿔줘" in prompt
    assert "과제 복습을 시간표에서 9월 8일 오전 10시로 옮겨줘" in prompt
    assert "과제 복습을 9월 11일로 미뤄줘" in prompt
    assert "마감 표현이 없으면" in prompt
    assert "날짜만 바꿔줘" in prompt
    assert "날짜·시각·duration 변경은 todo_mutation/update가 아니라 schedule_mutation" not in prompt


def test_tool_descriptions_separate_todo_data_from_schedule_placement():
    tools = create_agent_tools(BackendClient("http://java.test"), "")

    assert "마감일" in tools.todo_mutation.description
    assert "시간표" in tools.todo_mutation.description
    assert "시간표 배치" in tools.schedule_mutation.description
    assert "마감일을 변경하지 않습니다" in tools.schedule_mutation.description


def test_fallback_routes_date_only_defer_to_schedule_move():
    plan = fallback_intent_plan("과제 복습을 9월 11일로 미뤄줘")

    assert plan.intent is AgentIntent.SCHEDULE_MUTATION
    assert plan.operation.value == "move"
    assert plan.mutation_domain == "schedule"
    assert plan.slots["date"] == "2026-09-11"
    assert "dueDate" not in plan.slots
    assert plan.tool_candidates == ["todo_resolve", "schedule_mutation"]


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
