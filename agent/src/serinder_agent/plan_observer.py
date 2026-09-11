"""Graph v2의 도구 결과 관찰과 pending 계획 patch 계약.

Observer LLM은 조회 결과의 의미를 해석하지만 실행 상태를 직접 바꾸지 않는다.
이 모듈의 결정적 helper가 완료 단계 보존, patch 범위, 추가 단계 ID를 검사한다.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .task_plan import (
    StepInputBinding,
    StepStatus,
    TaskPlan,
    TaskPlanStepDecision,
    TaskStep,
)


class StepObservationPatch(BaseModel):
    """조회 결과나 HITL 답변으로 pending 단계에 적용할 부분 변경."""

    step_id: str = Field(alias="stepId")
    args: dict[str, Any] = Field(default_factory=dict)
    remove_binding_targets: list[str] = Field(default_factory=list, alias="removeBindingTargets")
    input_bindings: list[StepInputBinding] | None = Field(default=None, alias="inputBindings")
    depends_on: list[str] | None = Field(default=None, alias="dependsOn")

    model_config = ConfigDict(populate_by_name=True)


class PlanObservationDecision(BaseModel):
    """LLM이 실제 실행 결과를 읽고 반환하는 다음 행동 결정."""

    status: Literal["continue", "clarify", "complete", "blocked"] = "continue"
    facts: dict[str, Any] = Field(default_factory=dict)
    step_patches: list[StepObservationPatch] = Field(default_factory=list, alias="stepPatches")
    additional_steps: list[TaskPlanStepDecision] = Field(default_factory=list, alias="additionalSteps")
    skip_step_ids: list[str] = Field(default_factory=list, alias="skipStepIds")
    missing_fields: list[str] = Field(default_factory=list, alias="missingFields")
    question: str | None = None
    # Luna가 판단 필드는 모두 채우고 선택 설명만 생략하는 경우가 있다.
    # 설명 누락은 실행 계약 위반이 아니므로 구조화 출력 전체를 버리지 않는다.
    reason: str = ""

    model_config = ConfigDict(populate_by_name=True)


class PlanObservationRequest(BaseModel):
    """Observer가 원래 목표와 현재 실행 상태를 함께 읽는 입력."""

    question: str
    current_plan: TaskPlan = Field(alias="currentPlan")
    step_statuses: dict[str, str] = Field(default_factory=dict, alias="stepStatuses")
    step_results: dict[str, dict[str, Any]] = Field(default_factory=dict, alias="stepResults")
    step_errors: dict[str, str] = Field(default_factory=dict, alias="stepErrors")
    observed_step_ids: list[str] = Field(default_factory=list, alias="observedStepIds")
    conversation_history: list[Any] = Field(default_factory=list, alias="conversationHistory")
    request_now: datetime | None = Field(default=None, alias="requestNow")
    human_reply: str | None = Field(default=None, alias="humanReply")
    feedback: list[str] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


class ObservationApplyResult(BaseModel):
    """patch가 적용된 계획과 상태 변경."""

    plan: TaskPlan
    facts: dict[str, Any] = Field(default_factory=dict)
    skipped_step_ids: list[str] = Field(default_factory=list, alias="skippedStepIds")

    model_config = ConfigDict(populate_by_name=True)


def apply_observation_decision(
    plan: TaskPlan,
    decision: PlanObservationDecision,
    statuses: dict[str, str],
) -> ObservationApplyResult:
    """완료 단계는 보존하고 pending 단계에만 Observer patch를 적용한다."""

    terminal = {
        StepStatus.SUCCEEDED.value,
        StepStatus.FAILED.value,
        StepStatus.BLOCKED.value,
        StepStatus.SKIPPED.value,
    }
    step_map = {step.id: step for step in plan.steps}
    for patch in decision.step_patches:
        if patch.step_id not in step_map:
            raise ValueError(f"unknown step patch: {patch.step_id}")
        if statuses.get(patch.step_id) in terminal:
            # 이미 끝난 단계는 원본 그대로 보존한다. Observer가 오래된
            # 상태를 근거로 중복 patch를 반환해도 전체 요청을 실패시키지 않는다.
            continue
        current = step_map[patch.step_id]
        args = dict(current.args)
        args.update({key: value for key, value in patch.args.items() if value is not None})
        remove_targets = set(patch.remove_binding_targets) | set(patch.args)
        bindings = (
            list(patch.input_bindings)
            if patch.input_bindings is not None
            else [item for item in current.input_bindings if item.target_arg not in remove_targets]
        )
        deferred = [field for field in current.deferred_args if field not in patch.args]
        step_map[patch.step_id] = current.model_copy(
            update={
                "args": args,
                "input_bindings": bindings,
                "depends_on": list(patch.depends_on) if patch.depends_on is not None else current.depends_on,
                "deferred_args": deferred,
            }
        )

    existing_ids = set(step_map)
    additional: list[TaskStep] = []
    for raw in decision.additional_steps:
        if raw.id in existing_ids:
            raise ValueError(f"duplicate additional step: {raw.id}")
        existing_ids.add(raw.id)
        additional.append(TaskStep(**raw.model_dump(mode="python", by_alias=True)))

    skipped: list[str] = []
    for step_id in decision.skip_step_ids:
        if step_id not in step_map:
            raise ValueError(f"unknown skipped step: {step_id}")
        if statuses.get(step_id) in terminal:
            # 완료 이력은 되돌리지 않는다. 이미 끝난 단계를 다시 skip하라는
            # 중복 판단은 무시하되, 완료 단계 args patch는 위에서 계속 차단한다.
            continue
        skipped.append(step_id)

    ordered = [step_map[step.id] for step in plan.steps] + additional
    return ObservationApplyResult(
        plan=plan.model_copy(update={"steps": ordered}),
        facts=dict(decision.facts),
        skippedStepIds=skipped,
    )


__all__ = [
    "ObservationApplyResult",
    "PlanObservationDecision",
    "PlanObservationRequest",
    "StepObservationPatch",
    "apply_observation_decision",
]
