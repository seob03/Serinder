import pytest

from serinder_agent.models import ToolName, ToolOperation
from serinder_agent.plan_observer import (
    PlanObservationDecision,
    PlanObservationRequest,
    StepObservationPatch,
    apply_observation_decision,
)
from serinder_agent.task_plan import StepInputBinding, StepStatus, TaskPlan, TaskStep


def _plan() -> TaskPlan:
    return TaskPlan(
        goal="공지 마감 Todo 생성",
        summary="공지를 읽은 뒤 마감일을 반영",
        confidence=0.9,
        source="llm",
        steps=[
            TaskStep(
                id="read_notice",
                tool=ToolName.ACADEMIC_DETAIL,
                operation=ToolOperation.DETAIL,
                args={"noticeId": "notice-1"},
                output_keys=["notice", "notice.content"],
            ),
            TaskStep(
                id="create_todo",
                tool=ToolName.TODO_MUTATION,
                operation=ToolOperation.CREATE,
                args={"title": "교육 이수"},
                depends_on=["read_notice"],
                input_bindings=[
                    StepInputBinding(
                        targetArg="dueDate",
                        sourceStepId="read_notice",
                        sourcePath="notice.content",
                    )
                ],
                deferred_args=["dueDate"],
                requires_approval=True,
            ),
        ],
    )


def test_observation_patches_only_pending_step_and_replaces_semantic_binding() -> None:
    decision = PlanObservationDecision(
        status="continue",
        facts={"noticeDeadline": "2026-09-30T23:59:00+09:00"},
        stepPatches=[
            StepObservationPatch(
                stepId="create_todo",
                args={"dueDate": "2026-09-30T23:59:00+09:00"},
                removeBindingTargets=["dueDate"],
            )
        ],
        reason="공지 본문에서 이수 기한 확인",
    )

    result = apply_observation_decision(
        _plan(),
        decision,
        {"read_notice": StepStatus.SUCCEEDED.value, "create_todo": StepStatus.PENDING.value},
    )

    create = next(step for step in result.plan.steps if step.id == "create_todo")
    assert create.args["dueDate"] == "2026-09-30T23:59:00+09:00"
    assert create.deferred_args == []
    assert create.input_bindings == []
    assert result.facts["noticeDeadline"] == "2026-09-30T23:59:00+09:00"


def test_observation_preserves_completed_step_when_llm_returns_stale_patch() -> None:
    decision = PlanObservationDecision(
        status="continue",
        stepPatches=[StepObservationPatch(stepId="read_notice", args={"noticeId": "changed"})],
        reason="잘못된 완료 단계 수정",
    )

    result = apply_observation_decision(
        _plan(),
        decision,
        {"read_notice": StepStatus.SUCCEEDED.value},
    )

    assert result.plan.steps[0].args["noticeId"] == "notice-1"


def test_observation_ignores_redundant_skip_for_completed_step() -> None:
    decision = PlanObservationDecision(
        status="complete",
        skipStepIds=["read_notice"],
        reason="이미 완료한 조회 단계",
    )

    result = apply_observation_decision(
        _plan(),
        decision,
        {"read_notice": StepStatus.SUCCEEDED.value},
    )

    assert result.skipped_step_ids == []
    assert result.plan.steps[0] == _plan().steps[0]


def test_observation_reason_is_optional_for_structured_llm_output() -> None:
    decision = PlanObservationDecision.model_validate({
        "status": "continue",
        "facts": {"dueDate": "2026-09-30"},
    })

    assert decision.reason == ""


def test_observation_request_preserves_tool_error_codes() -> None:
    request = PlanObservationRequest(
        question="공지 상세 확인",
        currentPlan=_plan(),
        stepStatuses={"read_notice": StepStatus.FAILED.value},
        stepErrors={"read_notice": "NOTICE_NOT_FOUND"},
    )

    assert request.step_errors == {"read_notice": "NOTICE_NOT_FOUND"}
