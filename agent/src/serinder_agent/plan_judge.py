"""Graph v2의 선택형 LLM Judge.

Gate는 코드로 호출 필요성을 판정하고, 실제 Judge는 계획 의미를 검토한다.
Judge가 없는 테스트·오프라인 환경에서는 Gate를 통과한 계획을 그대로 승인할
수 있지만, Planner 오류를 v1 fallback으로 숨기지는 않는다.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field

from .contracts import TOOL_CONTRACTS
from .plan_validator import PlanValidationResult
from .task_plan import TaskPlan


class JudgeGateDecision(BaseModel):
    """Judge 호출 여부와 결정적 위험 사유."""

    required: bool
    reasons: list[str] = Field(default_factory=list)


class PlanJudgeDecision(BaseModel):
    """LLM Judge의 의미 검토 결과."""

    verdict: Literal["approve", "revise", "clarify", "deny"]
    reason: str
    feedback: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list, alias="missingFields")

    model_config = ConfigDict(populate_by_name=True)


class StructuredJudgeModel(Protocol):
    async def ainvoke(self, messages: list[Any]) -> Any:
        """구조화된 PlanJudgeDecision 또는 dict를 반환한다."""


def judge_gate(
    plan: TaskPlan,
    validation: PlanValidationResult | None,
    *,
    hitl_changed: bool = False,
) -> JudgeGateDecision:
    """복합성·위험도를 기준으로 Judge 호출 여부를 결정한다."""

    reasons: list[str] = []
    if len(plan.steps) > 1 or any(step.depends_on for step in plan.steps):
        reasons.append("multiple_steps")
    if len({step.tool for step in plan.steps}) > 1:
        reasons.append("multiple_domains")
    if any(not TOOL_CONTRACTS.get(step.tool, None).read_only for step in plan.steps if TOOL_CONTRACTS.get(step.tool)):
        reasons.append("risky_mutation")
    if validation is not None and validation.issues:
        reasons.append("validator_issue")
    if plan.source == "llm_repair":
        reasons.append("planner_repair")
    if hitl_changed:
        reasons.append("hitl_changed")
    return JudgeGateDecision(required=bool(reasons), reasons=reasons)


async def review_task_plan(
    model: StructuredJudgeModel,
    plan: TaskPlan,
    *,
    question: str,
    validation: PlanValidationResult | None = None,
    step_results: dict[str, dict[str, Any]] | None = None,
    step_statuses: dict[str, str] | None = None,
) -> PlanJudgeDecision:
    """LLM Judge에 계획을 보내고 허용된 결정만 반환한다."""

    if model is None:
        return PlanJudgeDecision(verdict="approve", reason="Judge model이 없는 오프라인 실행")
    payload = {
        "question": question,
        # Judge는 이미 실행한 read DAG를 다시 설계하지 않는다. Observer가
        # 구체화한 실행 직전 mutation과 그 근거만 좁게 검토한다.
        "pendingMutations": [
            step.model_dump(mode="json", by_alias=True)
            for step in plan.steps
            if step.requires_approval
            and (step_statuses or {}).get(step.id) not in {"succeeded", "failed", "blocked", "skipped"}
        ],
        "validation": validation.model_dump(mode="json", by_alias=True) if validation else None,
        "stepResults": step_results or {},
        "stepStatuses": step_statuses or {},
    }
    messages = [
        SystemMessage(
            content=(
                "너는 Serinder Graph v2의 실행 직전 변경 검토자다. 전체 계획을 다시 설계하지 말고 "
                "pendingMutations에 있는 변경만 실제 조회 결과와 비교한다. "
                "Validator가 allow이고 필수 인자가 구체 값으로 채워졌으면, 그 값의 출처가 inputBinding이 "
                "아니라 Observer 추출이라는 이유로 revise하지 않는다. 공지 content 전체를 날짜에 binding하라고 "
                "요구하지 않는다. 이번 주 목록·카테고리·조건부 실행·롤백처럼 현재 도구 계약에 없는 인자를 "
                "요구하지 않는다. 날짜와 요일 산술은 코드 Validator 책임이므로 직접 추측해 반려하지 않는다. "
                "revise는 잘못된 도구/operation, 실제 결과와 모순되는 값, 필수 인자 누락에만 사용한다. "
                "clarify는 조회 결과로 얻을 수 없는 사용자 선택이 꼭 필요할 때만 사용한다. "
                "조회 결과에서 확인된 값이 변경 인자에 반영됐는지와 승인 전 쓰기 금지만 검사한다. "
                "approve/revise/clarify/deny 중 하나만 반환한다."
            )
        ),
        HumanMessage(content=str(payload)),
    ]
    raw = await model.ainvoke(messages)
    if isinstance(raw, PlanJudgeDecision):
        return raw
    return PlanJudgeDecision.model_validate(raw)


__all__ = ["JudgeGateDecision", "PlanJudgeDecision", "judge_gate", "review_task_plan"]
