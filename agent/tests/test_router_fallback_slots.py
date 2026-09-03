from datetime import timedelta

from serinder_agent.crag import select_tools
from serinder_agent.date_range import resolve_planner_range
from serinder_agent.models import ToolName
from serinder_agent.models import AgentIntent, ToolOperation
from serinder_agent.router import fallback_intent_plan


def test_fallback_extracts_korean_weekday_time_and_clean_todo_title():
    question = "이번 주 금요일에 오전 10시에 과제 복습 todo 추가해줘"

    plan = fallback_intent_plan(question)

    expected_date = (resolve_planner_range(question).start.date() + timedelta(days=4)).isoformat()
    assert plan.slots["title"] == "과제 복습"
    assert plan.slots["date"] == expected_date
    assert plan.slots["dueDate"] == expected_date
    assert plan.slots["start"] == f"{expected_date}T10:00:00+09:00"
    assert plan.slots["duration"] == 60
    assert plan.tool_candidates == [ToolName.TODO_MUTATION.value, ToolName.SCHEDULE_MUTATION.value]


def test_fallback_tomorrow_schedule_uses_tomorrow_date():
    question = "내일 10시에 회의 일정 추가해줘"

    plan = fallback_intent_plan(question)

    expected_date = resolve_planner_range(question).start.date().isoformat()
    assert plan.intent is AgentIntent.TODO_CREATE
    assert plan.operation is ToolOperation.CREATE
    assert plan.slots["title"] == "회의"
    assert plan.slots["date"] == expected_date
    assert plan.slots["start"].startswith(f"{expected_date}T10:00")


def test_schedule_create_without_date_or_time_asks_hitl_for_missing_fields():
    plan = fallback_intent_plan("과제 복습을 일정에 추가해줘")

    decision = select_tools(plan)

    assert plan.slots["title"] == "과제 복습"
    assert decision.status == "clarify"
    assert decision.missing_fields == ["date", "start", "duration"]


def test_fallback_delete_plan_carries_delete_operation_outside_slots():
    plan = fallback_intent_plan("todo-123 삭제해줘")

    assert plan.intent is AgentIntent.TODO_DELETE
    assert plan.operation is ToolOperation.DELETE
    assert plan.tool_candidates == [
        ToolName.TODO_RESOLVE.value,
        ToolName.TODO_MUTATION.value,
    ]


def test_fallback_extracts_new_title_from_todo_title_change_request():
    plan = fallback_intent_plan("운영체제 과제 제목을 복습 제출로 바꿔줘")

    assert plan.intent is AgentIntent.TODO_UPDATE
    assert plan.slots["targetQuery"] == "운영체제 과제"
    assert plan.slots["title"] == "복습 제출"
