from serinder_agent.crag import select_tools
from serinder_agent.models import AgentIntent, IntentPlan, ToolName, ToolOperation
from serinder_agent.router import fallback_intent_plan


def test_crag_filters_todo_resolve_from_read_only_planner_query():
    plan = IntentPlan(
        intent=AgentIntent.COMPOSITE_READ,
        tool_candidates=["planner_query", "todo_resolve", "planner_query"],
        slots={"from": "2026-09-07", "to": "2026-09-13"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [ToolName.PLANNER_QUERY]


def test_crag_adds_search_before_detail_when_detail_intent_has_only_query():
    plan = IntentPlan(
        intent=AgentIntent.NOTICE_DETAIL,
        tool_candidates=["academic_detail"],
        slots={"query": "폭력예방교육"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.ACADEMIC_SEARCH,
        ToolName.ACADEMIC_DETAIL,
    ]
    assert decision.tool_plan.calls[1].depends_on == [ToolName.ACADEMIC_SEARCH.value]


def test_crag_connects_notice_search_to_detail_only_when_detail_requested():
    plan = IntentPlan(
        intent=AgentIntent.NOTICE_SEARCH,
        tool_candidates=["academic_search"],
        slots={"query": "폭력예방교육", "needsDetail": True},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.ACADEMIC_SEARCH,
        ToolName.ACADEMIC_DETAIL,
    ]


def test_crag_never_changes_delete_into_create_when_operation_is_missing():
    plan = IntentPlan(
        intent=AgentIntent.TODO_DELETE,
        tool_candidates=["todo_mutation"],
        slots={"targetQuery": "운영체제 과제"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    mutation = next(call for call in decision.tool_plan.calls if call.tool is ToolName.TODO_MUTATION)
    assert mutation.operation is ToolOperation.DELETE


def test_fallback_does_not_treat_mibaechi_as_schedule_analysis_request():
    plan = fallback_intent_plan("이번 주 공지와 시간표, 미배치 Todo를 한 번에 보여줘")

    assert ToolName.SCHEDULE_ANALYSIS.value not in plan.tool_candidates
