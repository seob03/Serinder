import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from serinder_agent.task_plan import (
    LLMTaskPlanDecision,
    StepInputBinding,
    TaskPlan,
    TaskPlanGenerationRequest,
    TaskStep,
)
from serinder_agent.models import ToolName, ToolOperation
from evaluate_llm_task_plan_e2e import (
    RecordingJudge,
    ReplayRouter,
    _safe_reply,
    _score_execution,
    load_cases,
    redact_trace,
    score_task_plan,
)


def test_score_task_plan_checks_expected_edges_and_bindings() -> None:
    case = {
        "requiredSteps": [
            {"tool": "academic_search", "operation": "search"},
            {"tool": "academic_detail", "operation": "detail"},
        ],
        "requiredBindings": [
            {
                "sourceStep": "search",
                "sourcePath": "selectedNotice.id",
                "targetArg": "noticeId",
            }
        ],
    }
    plan = TaskPlan(
        goal="notice_detail",
        summary="검색 후 상세 조회",
        confidence=0.9,
        source="llm",
        steps=[
            TaskStep(
                id="search",
                tool=ToolName.ACADEMIC_SEARCH,
                operation=ToolOperation.SEARCH,
                args={"query": "장학"},
                output_keys=["selectedNotice.id"],
            ),
            TaskStep(
                id="detail",
                tool=ToolName.ACADEMIC_DETAIL,
                operation=ToolOperation.DETAIL,
                depends_on=["search"],
                input_bindings=[
                    StepInputBinding(
                        targetArg="noticeId",
                        sourceStepId="search",
                        sourcePath="selectedNotice.id",
                    )
                ],
            ),
        ],
    )

    score = score_task_plan(case, plan)

    assert score["missingSteps"] == []
    assert score["missingBindings"] == []
    assert score["dependencyEdges"] == [["search", "detail"]]


def test_execution_score_uses_outcome_before_required_route_steps() -> None:
    case = {
        "requiredSteps": [
            {"tool": "academic_search", "operation": "search"},
            {"tool": "academic_detail", "operation": "detail"},
            {"tool": "planner_query", "operation": "query"},
            {"tool": "deadline_summary", "operation": "summarize"},
            {"tool": "todo_mutation", "operation": "create"},
        ],
        "acceptableRoutes": [
            [
                {"tool": "academic_search", "operation": "search"},
                {"tool": "academic_detail", "operation": "detail"},
                {"tool": "planner_query", "operation": "query"},
                {"tool": "deadline_summary", "operation": "summarize"},
                {"tool": "todo_mutation", "operation": "create"},
            ]
        ],
        "approvalRequired": True,
        "expectedOutcome": {
            "status": "completed",
            "noticeIds": ["notice-svp"],
            "facts": {"noticeDeadline": "2026-09-30"},
            "mutations": [
                {
                    "operation": "create",
                    "titleContains": "폭력예방교육",
                    "dueDate": "2026-09-30",
                }
            ],
        },
    }
    response = SimpleNamespace(
        status="completed",
        intent=SimpleNamespace(value="composite_read"),
        data={"notice": {"id": "notice-svp"}},
        metadata={"observedFacts": {"noticeDeadline": "2026-09-30"}},
    )
    replay = {
        "response": response,
        "calls": [
            {"tool": "academic_search", "query": "폭력예방교육"},
            {"tool": "academic_detail", "noticeId": "notice-svp"},
            {"tool": "todo_mutation", "operation": "create", "id": "todo-created-1"},
        ],
        "client": SimpleNamespace(
            todos={
                "todo-created-1": {
                    "id": "todo-created-1",
                    "title": "폭력예방교육 이수",
                    "dueAt": "2026-09-30",
                }
            }
        ),
        "transcript": [
            {"status": "awaiting_approval", "writeCallCount": 0, "hitlReply": "승인"},
            {"status": "completed", "writeCallCount": 1},
        ],
        "plannerMode": "llm",
        "observerMode": "llm",
        "replanCount": 0,
    }

    passed, failures, details = _score_execution(case, replay)

    assert passed is True
    assert failures == []
    assert details["route"]["passed"] is False


def test_redact_trace_removes_cookie_values() -> None:
    payload = redact_trace({"cookie": "secret", "question": "공지", "nested": {"cookie": "also-secret"}})

    assert "secret" not in json.dumps(payload)
    assert payload["question"] == "공지"


def _record() -> dict:
    return {
        "intentPlan": {
            "intent": "notice_list",
            "toolCandidates": ["academic_list"],
            "source": "llm",
        },
        "taskPlan": {
            "goal": "notice_list",
            "summary": "공지 목록 조회",
            "confidence": 0.9,
            "steps": [],
        },
    }


def test_replay_router_keeps_judge_disabled_by_default() -> None:
    router = ReplayRouter(_record())

    assert router.judge_model is None


@pytest.mark.asyncio
async def test_replay_router_uses_planner_for_judge_repair() -> None:
    class RepairRouter:
        def __init__(self):
            self.calls = []

        async def task_plan(self, request):
            self.calls.append(request)
            return LLMTaskPlanDecision(
                goal="notice_list",
                summary="재계획",
                confidence=0.8,
                steps=[],
            )

    repair_router = RepairRouter()
    router = ReplayRouter(_record(), repair_router=repair_router)
    request = TaskPlanGenerationRequest(
        question="공지 목록 보여줘",
        intentPlan={"intent": "notice_list", "source": "llm"},
        currentPlan={
            "goal": "notice_list",
            "summary": "기존",
            "confidence": 0.5,
            "source": "llm",
            "steps": [],
        },
        feedback=["계약 오류"],
    )

    result = await router.task_plan(request)

    assert result.summary == "재계획"
    assert len(repair_router.calls) == 1


@pytest.mark.asyncio
async def test_replay_router_replans_after_hitl_even_when_judge_is_off() -> None:
    router = ReplayRouter(_record())
    request = TaskPlanGenerationRequest(
        question="공지 목록 보여줘\n사용자 추가 답변: 이번 주로 해줘",
        intentPlan={"intent": "notice_list", "source": "llm"},
        currentPlan={
            "goal": "notice_list",
            "summary": "기존",
            "confidence": 0.5,
            "source": "llm",
            "steps": [],
        },
    )

    result = await router.task_plan(request)

    assert result is not router._task_plan
    assert router.replan_count == 1
    assert router.planner_mode == "fallback"


@pytest.mark.asyncio
async def test_replay_router_forwards_hitl_reinterpretation_to_llm_router() -> None:
    class ReinterpretRouter:
        def __init__(self):
            self.calls = []

        async def reinterpret(self, request):
            self.calls.append(request)
            return {
                "slots": {"title": "회의 준비"},
                "unresolvedFields": [],
                "confidence": 0.95,
            }

    delegate = ReinterpretRouter()
    router = ReplayRouter(_record(), reinterpret_router=delegate)
    request = object()

    result = await router.reinterpret(request)

    assert result["slots"]["title"] == "회의 준비"
    assert delegate.calls == [request]


@pytest.mark.asyncio
async def test_replay_router_forwards_observation_to_llm_router() -> None:
    class ObservationRouter:
        def __init__(self):
            self.calls = []

        async def observe(self, request):
            self.calls.append(request)
            return {"status": "continue", "facts": {"deadline": "2026-09-30"}, "reason": "확인"}

    delegate = ObservationRouter()
    router = ReplayRouter(_record(), observation_router=delegate)
    request = object()

    result = await router.observe(request)

    assert result["facts"]["deadline"] == "2026-09-30"
    assert delegate.calls == [request]


@pytest.mark.asyncio
async def test_recording_judge_preserves_structured_result_and_trace() -> None:
    class Judge:
        async def ainvoke(self, messages):
            return {
                "verdict": "approve",
                "reason": "계약과 질문이 일치합니다.",
                "feedback": [],
                "missing_fields": [],
            }

    recorder = RecordingJudge(Judge())
    result = await recorder.ainvoke([])

    assert result.verdict == "approve"
    assert len(recorder.decisions) == 1


def test_safe_reply_uses_case_specific_natural_hitl_answers() -> None:
    case = {
        "hitlReplies": {
            "selection": {"todo": "1번 (운영체제 과제)"},
            "fields": ["기간은 이번 주(9월 7일~9월 13일)로 해줘."],
            "approval": "승인",
        }
    }

    response_type = type(
        "Response",
        (),
        {"metadata": {"selectionType": "todo"}, "status": "needs_input"},
    )
    selection, index = _safe_reply(case, response_type(), 0)

    response_type.metadata = {}
    fields, next_index = _safe_reply(case, response_type(), index)

    response_type.status = "awaiting_approval"
    approval, _ = _safe_reply(case, response_type(), next_index)

    assert selection == "1번 (운영체제 과제)"
    assert fields == "기간은 이번 주(9월 7일~9월 13일)로 해줘."
    assert approval == "승인"


def test_safe_reply_never_silently_falls_back_to_this_week() -> None:
    case = {"hitlReplies": {"fields": []}}
    response = type("Response", (), {"metadata": {}, "status": "needs_input"})()

    with pytest.raises(ValueError, match="case-specific HITL reply"):
        _safe_reply(case, response, 0)


def test_dynamic_challenge_cases_have_hitl_reply_fixtures() -> None:
    cases = load_cases()

    assert len(cases) == 60
    assert all(isinstance(case.get("hitlReplies"), dict) for case in cases)
    assert all(case["hitlReplies"].get("fields") for case in cases)
    assert all(
        str(case["hitlReplies"]["fields"][0]).strip() != "이번 주"
        for case in cases
    )


def test_semantic_selection_target_maps_to_current_ui_position() -> None:
    case = {"hitlReplies": {"selectionTargets": {"notice": "notice-os"}}}
    response = SimpleNamespace(status="needs_input", metadata={
        "selectionType": "notice", "candidateOptions": [{"id": "other"}, {"id": "notice-os"}],
    })
    assert _safe_reply(case, response, 0) == ("2번", 0)
    response.metadata["candidateOptions"] = [{"id": "other"}]
    assert _safe_reply(case, response, 0) == ("해당 없음", 0)


def test_missing_team_todo_is_never_replaced_by_unrelated_first_candidate() -> None:
    case = {"hitlReplies": {"selectionCriteria": {"todo": {"titleContains": "팀플"}}}}
    response = SimpleNamespace(status="needs_input", metadata={"selectionType": "todo", "candidateOptions": [{"id": "todo-os", "title": "운영체제 과제"}]})
    assert _safe_reply(case, response, 0) == ("해당 없음", 0)
    response.metadata["candidateOptions"].append({"id": "actual-created-id", "title": "팀플 준비"})
    assert _safe_reply(case, response, 0) == ("2번", 0)


def test_slot_reply_answers_only_requested_fields_and_rejects_unknown_slot() -> None:
    case = {"hitlReplies": {"fieldReplies": {"query": "검색어는 운영체제 과제야.", "from": "9월 7일부터", "to": "9월 13일까지"}}}
    response = SimpleNamespace(status="needs_input", metadata={"missingFields": ["search_notice.query"]})
    assert _safe_reply(case, response, 0)[0] == "검색어는 운영체제 과제야."
    response.metadata["missingFields"] = ["query_planner.from", "query_planner.to"]
    assert _safe_reply(case, response, 0)[0] == "9월 7일부터 9월 13일까지"
    response.metadata["missingFields"] = ["todoId"]
    with pytest.raises(ValueError, match="slot reply missing"):
        _safe_reply(case, response, 0)


@pytest.mark.asyncio
async def test_replay_accepts_real_v2_ui_approval_and_records_verified_write(monkeypatch) -> None:
    import evaluate_llm_task_plan_e2e as runner
    from evaluate_graph_v3_e2e import offline_network_guard
    record = {"intentPlan": {"intent": "todo_create", "toolCandidates": ["todo_mutation"],
                             "operation": "create", "slots": {"title": "준비"}, "source": "llm"},
              "taskPlan": {"goal": "todo_create", "summary": "생성", "confidence": 1,
                           "steps": [{"id": "create", "kind": "todo_create", "args": {"title": "준비"}, "requiresApproval": True}]}}
    with offline_network_guard():
        replay = await runner._drive_replay({"id": "TEST", "query": "준비 생성", "hitlReplies": {"approval": "승인"}}, record,
                                      version="v2", repeat=1, judge_mode="off", fixture_profile="robust")
    assert replay["transcript"][0]["resume"] == {"approved": True}
    assert replay["transcript"][1]["status"] == "completed"
    assert replay["storedState"]["todos"]["todo-created-1"]["title"] == "준비"
    assert replay["transcript"][0]["writeCallCount"] == 0
    assert replay["transcript"][0]["hitlReply"] == "승인"
    assert replay["transcript"][1]["writeCallCount"] == 1


@pytest.mark.asyncio
async def test_created_selection_distinguishes_public_ids_and_explains_identical_public_rows():
    from copy import deepcopy
    from evaluate_fixture_e2e import FixtureBackendClient
    backend = FixtureBackendClient(fixture_profile="robust")
    initial = deepcopy(backend.todos)
    old = backend.todos["todo-meeting"]
    created = await backend.create_todo("", {"title": old["title"], "subject": old["subject"]})
    context = {"initialTodos": initial, "todos": backend.todos, "calls": backend.calls, "transcript": []}
    case = {"hitlReplies": {"selectionCriteria": {"todo": {"createdInRun": True}}}}
    response = SimpleNamespace(status="needs_input", metadata={
        "selectionType": "todo", "candidateOptions": [old, created],
    })
    assert _safe_reply(case, response, 0, context) == ("2번", 0)
    response.metadata["candidateOptions"] = [
        {"title": item["title"], "courseName": item["subject"]} for item in (old, created)]
    assert _safe_reply(case, response, 0, context) == ("방금 만든 Todo를 선택할게요.", 0)
    response.metadata["candidateOptions"] = response.metadata["candidateOptions"][:1]
    assert _safe_reply(case, response, 0, context)[0] == "방금 만든 Todo를 선택할게요."
    context["calls"] = []
    assert _safe_reply(case, response, 0, context)[0] == "해당 없음"


@pytest.mark.asyncio
@pytest.mark.parametrize("structured", [False, True])
async def test_created_selection_applies_optional_title_only_after_actual_delivery(structured):
    from copy import deepcopy
    from evaluate_fixture_e2e import FixtureBackendClient
    backend = FixtureBackendClient(fixture_profile="robust")
    initial = deepcopy(backend.todos)
    created = await backend.create_todo("", {"title": "복습 정리"})
    case = {"hitlReplies": {"selectionCriteria": {"todo": {"createdInRun": True, "title": "복습"}},
                            "fieldReplies": {"title": "제목은 복습으로 해줘."}}}
    response = SimpleNamespace(status="needs_input", metadata={"selectionType": "todo", "candidateOptions": [created]})
    context = {"initialTodos": initial, "todos": backend.todos, "calls": backend.calls, "transcript": []}
    assert _safe_reply(case, response, 0, context)[0] == "1번"
    context["transcript"] = [{"hitlReply": {"title": "복습"} if structured else "제목은 복습으로 해줘.",
                              "metadata": {"missingFields": ["title"]}}]
    assert _safe_reply(case, response, 0, context)[0] == "해당 없음"


def test_public_target_alias_normalization_keeps_duplicate_titles_ambiguous():
    from evaluate_graph_v3_e2e import hitl_reply
    from serinder_agent.models import AgentResponse
    case = {"hitlReplies": {"selectionTargets": {"todo": "hidden-target"}}}
    snapshot = {"todos": {"hidden-target": {"id": "hidden-target", "title": "과제", "subject": "운영체제"}}}
    response = AgentResponse(intent="todo_update", status="needs_input", answer="선택", metadata={
        "pendingKind": "selection", "interruptId": "i", "selectionType": "todo",
        "candidates": [{"choice": 1, "title": "과제", "courseName": "운영체제"},
                       {"choice": 2, "title": "과제", "subject": "운영체제"}],
    })
    from evaluate_graph_v3_e2e import HITLPolicyUnsupported
    with pytest.raises(HITLPolicyUnsupported, match="ambiguous_match"):
        hitl_reply(case, response, "v3", 0, snapshot)
    assert "hidden-target" not in json.dumps(response.metadata)
