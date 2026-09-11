import json
import sys
from pathlib import Path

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
