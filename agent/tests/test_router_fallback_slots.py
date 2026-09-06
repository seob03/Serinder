from datetime import timedelta

from serinder_agent.crag import select_tools
from serinder_agent.date_range import resolve_planner_range
from serinder_agent.models import ToolName
from serinder_agent.models import AgentIntent, ToolOperation
from serinder_agent.router import fallback_intent_plan, supplement_intent_plan
from serinder_agent.models import IntentPlan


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


def test_fallback_planner_query_keeps_task_qualifier_for_result_filtering():
    plan = fallback_intent_plan("과제 일정 todo 다 보여줘")

    assert plan.intent is AgentIntent.PLANNER_LIST
    assert plan.slots["todoQuery"] == "과제"


def test_fallback_does_not_use_generic_schedule_word_as_todo_title():
    plan = fallback_intent_plan("내일 10시에 일정 하나 추가해줘")

    assert "title" not in plan.slots


def test_supplement_replaces_provider_noise_in_planner_qualifier():
    provider_plan = IntentPlan(
        intent=AgentIntent.PLANNER_LIST,
        tool_candidates=[ToolName.PLANNER_QUERY.value],
        slots={"todoQuery": "시간표와"},
        source="llm",
    )

    supplemented = supplement_intent_plan(provider_plan, "이번 주 시간표와 Todo 보여줘")

    assert "todoQuery" not in supplemented.slots


def test_supplement_keeps_llm_semantic_planner_query_instead_of_fallback_parser():
    provider_plan = IntentPlan(
        intent=AgentIntent.PLANNER_LIST,
        tool_candidates=[ToolName.PLANNER_QUERY.value],
        slots={"todoQuery": "운영체제 과제"},
        source="llm",
    )

    supplemented = supplement_intent_plan(provider_plan, "운영체제 과제 일정 보여줘")

    assert supplemented.slots["todoQuery"] == "운영체제 과제"


def test_supplement_removes_trailing_planner_routing_noun_from_llm_query():
    provider_plan = IntentPlan(
        intent=AgentIntent.PLANNER_LIST,
        tool_candidates=[ToolName.PLANNER_QUERY.value],
        slots={"todoQuery": "운영체제 과제 일정"},
        source="llm",
    )

    supplemented = supplement_intent_plan(provider_plan, "운영체제 과제 일정 보여줘")

    assert supplemented.slots["todoQuery"] == "운영체제 과제"


def test_supplement_does_not_trim_meaningful_korean_word_ending_with_particle():
    provider_plan = IntentPlan(
        intent=AgentIntent.PLANNER_LIST,
        tool_candidates=[ToolName.PLANNER_QUERY.value],
        slots={"todoQuery": "수학과"},
        source="llm",
    )

    supplemented = supplement_intent_plan(provider_plan, "수학과 일정 보여줘")

    assert supplemented.slots["todoQuery"] == "수학과"


def test_supplement_drops_structural_llm_planner_query():
    provider_plan = IntentPlan(
        intent=AgentIntent.PLANNER_LIST,
        tool_candidates=[ToolName.PLANNER_QUERY.value],
        slots={"todoQuery": "시간표에서"},
        source="llm",
    )

    supplemented = supplement_intent_plan(provider_plan, "이번 주 시간표에서 일정 보여줘")

    assert "todoQuery" not in supplemented.slots


def test_supplement_does_not_infer_planner_query_from_original_question_for_llm_plan():
    provider_plan = IntentPlan(
        intent=AgentIntent.PLANNER_LIST,
        tool_candidates=[ToolName.PLANNER_QUERY.value],
        slots={},
        source="llm",
    )

    supplemented = supplement_intent_plan(provider_plan, "운영체제 과제 일정 보여줘")

    assert "todoQuery" not in supplemented.slots


def test_supplement_canonicalizes_explicit_llm_date_range():
    provider_plan = IntentPlan(
        intent=AgentIntent.PLANNER_LIST,
        tool_candidates=[ToolName.PLANNER_QUERY.value],
        slots={
            "from": "2026-08-31T00:00:00+09:00",
            "to": "2026-09-06T23:59:59.999999+09:00",
        },
        source="llm",
    )

    supplemented = supplement_intent_plan(
        provider_plan,
        "9월 1일부터 9월 7일까지 일정 보여줘",
    )

    assert supplemented.slots["from"].startswith("2026-09-01T00:00:00")
    assert supplemented.slots["to"].startswith("2026-09-07T23:59:59")


def test_supplement_does_not_extract_llm_todo_title_from_original_sentence():
    provider_plan = IntentPlan(
        intent=AgentIntent.TODO_CREATE,
        tool_candidates=[ToolName.TODO_MUTATION.value],
        operation=ToolOperation.CREATE,
        slots={
            "date": "2026-09-03",
            "start": "2026-09-03T10:00:00+09:00",
            "duration": 60,
        },
        source="llm",
    )

    supplemented = supplement_intent_plan(provider_plan, "내일 10시에 회의 준비 일정 추가해줘")

    assert "title" not in supplemented.slots


def test_supplement_normalizes_provider_todo_title_spacing_without_reparsing():
    provider_plan = IntentPlan(
        intent=AgentIntent.TODO_CREATE,
        tool_candidates=[ToolName.TODO_MUTATION.value],
        operation=ToolOperation.CREATE,
        slots={"title": "  회의   준비  "},
        source="llm",
    )

    supplemented = supplement_intent_plan(provider_plan, "회의 준비 일정 추가해줘")

    assert supplemented.slots["title"] == "회의 준비"
