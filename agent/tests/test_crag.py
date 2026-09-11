from serinder_agent.crag import select_tools, validate_tool_candidates
from serinder_agent.models import AgentIntent, IntentPlan, LLMRouteDecision, ToolName, ToolOperation


def test_crag_selects_independent_notice_and_planner_reads():
    plan = IntentPlan(
        intent=AgentIntent.COMPOSITE_READ,
        tool_candidates=["academic_list", "planner_query"],
        slots={"from": "2026-09-07", "to": "2026-09-13"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.ACADEMIC_LIST,
        ToolName.PLANNER_QUERY,
    ]
    assert all(call.depends_on == [] for call in decision.tool_plan.calls)


def test_crag_adds_planner_dependency_for_deadline_summary_candidate():
    plan = IntentPlan(
        intent=AgentIntent.DEADLINE_SUMMARY,
        tool_candidates=[ToolName.DEADLINE_SUMMARY.value],
        slots={"from": "2026-09-07", "to": "2026-09-13"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.PLANNER_QUERY,
        ToolName.DEADLINE_SUMMARY,
    ]
    assert decision.tool_plan.calls[1].depends_on == [ToolName.PLANNER_QUERY.value]


def test_crag_adds_planner_dependency_for_schedule_analysis_candidate():
    plan = IntentPlan(
        intent=AgentIntent.SCHEDULE_ANALYSIS,
        tool_candidates=[ToolName.SCHEDULE_ANALYSIS.value],
        slots={"from": "2026-09-07", "to": "2026-09-13"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.PLANNER_QUERY,
        ToolName.SCHEDULE_ANALYSIS,
    ]


def test_crag_keeps_notice_search_detail_dependency():
    plan = IntentPlan(
        intent=AgentIntent.NOTICE_SEARCH,
        tool_candidates=["academic_search", "academic_detail"],
        slots={"query": "폭력예방교육", "noticeId": "notice-1"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.ACADEMIC_SEARCH,
        ToolName.ACADEMIC_DETAIL,
    ]
    assert decision.tool_plan.calls[1].depends_on == ["academic_search"]


def test_crag_allows_detail_to_wait_for_search_result_id():
    plan = IntentPlan(
        intent=AgentIntent.NOTICE_DETAIL,
        tool_candidates=["academic_search", "academic_detail"],
        slots={"query": "폭력예방교육"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    detail = decision.tool_plan.calls[1]
    assert detail.depends_on == ["academic_search"]
    assert detail.args["noticeId"] == "__pending_notice_id__"


def test_crag_requests_only_missing_write_fields():
    plan = IntentPlan(
        intent=AgentIntent.TODO_CREATE,
        tool_candidates=["todo_mutation"],
        slots={"operation": "create"},
    )

    decision = select_tools(plan)

    assert decision.status == "clarify"
    assert decision.missing_fields == ["title"]
    assert decision.tool_plan.calls == []


def test_crag_does_not_include_exam_syllabus_tool():
    plan = IntentPlan(
        intent=AgentIntent.UNSUPPORTED,
        tool_candidates=["assessment_dates"],
        slots={"courseId": "course-1"},
    )

    decision = select_tools(plan)

    assert decision.status == "deny"
    assert "assessment_dates" in decision.reason


def test_crag_derives_delete_operation_from_delete_intent_when_slot_is_missing():
    plan = IntentPlan(
        intent=AgentIntent.TODO_DELETE,
        tool_candidates=["todo_mutation"],
        slots={"itemId": "todo-1"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.TODO_RESOLVE,
        ToolName.TODO_MUTATION,
    ]
    assert decision.tool_plan.calls[1].operation is ToolOperation.DELETE
    assert decision.tool_plan.calls[1].args["itemId"] == "todo-1"


def test_crag_maps_todo_query_hitl_field_to_resolver_target_query():
    plan = IntentPlan(
        intent=AgentIntent.TODO_DELETE,
        tool_candidates=["todo_resolve", "todo_mutation"],
        operation=ToolOperation.DELETE,
        slots={"todoQuery": "운영체제 과제"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    resolver = decision.tool_plan.calls[0]
    assert resolver.tool is ToolName.TODO_RESOLVE
    assert resolver.args["targetQuery"] == "운영체제 과제"
    assert "itemId" not in decision.tool_plan.calls[1].args


def test_crag_keeps_notice_query_separate_from_todo_target_query():
    """복합 요청에서 공지 검색어가 Todo resolver 검색어로 새지 않는다."""

    plan = IntentPlan(
        intent=AgentIntent.TODO_UPDATE,
        tool_candidates=[
            "academic_search",
            "academic_detail",
            "todo_resolve",
            "todo_mutation",
        ],
        operation=ToolOperation.UPDATE,
        slots={
            "query": "폭력예방교육",
            "needsDetail": True,
            "targetQuery": "과제 복습",
            "title": "복습 제출",
        },
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    search = next(call for call in decision.tool_plan.calls if call.tool is ToolName.ACADEMIC_SEARCH)
    resolver = next(call for call in decision.tool_plan.calls if call.tool is ToolName.TODO_RESOLVE)
    assert search.args["query"] == "폭력예방교육"
    assert resolver.args["targetQuery"] == "과제 복습"
    assert resolver.args.get("query") is None


def test_crag_allows_todo_selection_without_an_initial_query():
    plan = IntentPlan(
        intent=AgentIntent.TODO_DELETE,
        tool_candidates=["todo_resolve", "todo_mutation"],
        operation=ToolOperation.DELETE,
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.TODO_RESOLVE,
        ToolName.TODO_MUTATION,
    ]


def test_crag_infers_todo_resolver_when_update_plan_omits_tool_candidates():
    plan = IntentPlan(intent=AgentIntent.TODO_UPDATE, operation=ToolOperation.UPDATE)

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.TODO_RESOLVE,
        ToolName.TODO_MUTATION,
    ]


def test_crag_does_not_default_generic_todo_mutation_to_create():
    plan = IntentPlan(
        intent=AgentIntent.UNSUPPORTED,
        tool_candidates=["todo_mutation"],
        slots={"title": "복습"},
    )

    decision = select_tools(plan)

    assert decision.status == "clarify"
    assert decision.missing_fields == ["operation"]


def test_crag_denies_todo_operation_that_conflicts_with_intent():
    plan = IntentPlan(
        intent=AgentIntent.TODO_DELETE,
        tool_candidates=["todo_mutation"],
        operation=ToolOperation.CREATE,
        slots={"title": "복습"},
    )

    decision = select_tools(plan)

    assert decision.status == "deny"
    assert "일치하지 않습니다" in (decision.reason or "")


def test_crag_uses_top_level_operation_for_schedule_mutation():
    plan = IntentPlan(
        intent=AgentIntent.SCHEDULE_MUTATION,
        tool_candidates=["schedule_mutation"],
        operation=ToolOperation.MOVE,
        slots={
            "todoId": "todo-1",
            "date": "2026-09-08",
            "start": "2026-09-08T10:00:00+09:00",
            "duration": 60,
        },
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert decision.tool_plan.calls[0].operation is ToolOperation.MOVE


def test_crag_allows_date_only_schedule_move_without_inventing_time():
    plan = IntentPlan(
        intent=AgentIntent.SCHEDULE_MUTATION,
        tool_candidates=["todo_resolve", "schedule_mutation"],
        operation=ToolOperation.MOVE,
        mutation_domain="schedule",
        slots={"targetQuery": "과제 복습", "date": "2026-09-11"},
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.TODO_RESOLVE,
        ToolName.SCHEDULE_MUTATION,
    ]
    assert decision.tool_plan.calls[1].args["date"] == "2026-09-11"
    assert "start" not in decision.tool_plan.calls[1].args
    assert "duration" not in decision.tool_plan.calls[1].args


def test_crag_treats_new_scheduled_title_as_create_before_schedule_place():
    plan = IntentPlan(
        intent=AgentIntent.SCHEDULE_MUTATION,
        tool_candidates=["schedule_mutation"],
        operation=ToolOperation.PLACE,
        slots={
            "title": "회의",
            "date": "2026-09-04",
            "start": "2026-09-04T10:00:00+09:00",
            "duration": 60,
            "operation": "place",
        },
    )

    decision = select_tools(plan, {"question": "내일 10시에 회의 일정 추가해줘"})

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.TODO_MUTATION,
        ToolName.SCHEDULE_MUTATION,
    ]
    assert decision.tool_plan.calls[0].operation is ToolOperation.CREATE
    assert decision.tool_plan.calls[1].operation is ToolOperation.PLACE
    assert decision.tool_plan.calls[1].depends_on == [ToolName.TODO_MUTATION.value]


def test_crag_adds_todo_create_when_create_plan_only_proposes_schedule_tool():
    plan = IntentPlan(
        intent=AgentIntent.TODO_CREATE,
        tool_candidates=["schedule_mutation"],
        operation=ToolOperation.CREATE,
        slots={
            "title": "회의",
            "date": "2026-09-04",
            "start": "2026-09-04T10:00:00+09:00",
            "duration": 60,
        },
    )

    decision = select_tools(plan, {"question": "내일 10시에 회의 일정 추가해줘"})

    assert decision.status == "allow"
    assert decision.tool_plan.calls[0].tool is ToolName.TODO_MUTATION
    assert decision.tool_plan.calls[0].operation is ToolOperation.CREATE


def test_crag_adds_schedule_call_when_create_plan_contains_start_time():
    plan = IntentPlan(
        intent=AgentIntent.TODO_CREATE,
        tool_candidates=["todo_mutation"],
        operation=ToolOperation.CREATE,
        slots={
            "title": "회의",
            "date": "2026-09-04",
            "start": "2026-09-04T10:00:00+09:00",
            "duration": 60,
        },
    )

    decision = select_tools(plan, {"question": "내일 10시에 회의 일정 추가해줘"})

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.TODO_MUTATION,
        ToolName.SCHEDULE_MUTATION,
    ]
    assert decision.tool_plan.calls[1].depends_on == [ToolName.TODO_MUTATION.value]


def test_llm_route_decision_exposes_tool_candidates_and_operation():
    decision = LLMRouteDecision.model_validate(
        {
            "intent": "todo_delete",
            "toolCandidates": ["todo_mutation"],
            "operation": "delete",
            "slots": {"itemId": "todo-1"},
        }
    )

    plan = decision.to_intent_plan()

    assert plan.tool_candidates == ["todo_mutation"]
    assert plan.operation is ToolOperation.DELETE


def test_validate_tool_candidates_does_not_insert_notice_search():
    plan = IntentPlan(
        intent=AgentIntent.NOTICE_DETAIL,
        tool_candidates=["academic_detail"],
        slots={"noticeId": "notice-1"},
        source="llm",
    )

    result = validate_tool_candidates(plan)

    assert result.status == "allow"
    assert result.allowed_tools == ["academic_detail"]


def test_validate_tool_candidates_rejects_unknown_tool():
    plan = IntentPlan(
        intent=AgentIntent.COMPOSITE_READ,
        tool_candidates=["made_up_tool"],
        source="llm",
    )

    result = validate_tool_candidates(plan)

    assert result.status == "deny"
    assert result.rejected_tools == ["made_up_tool"]
