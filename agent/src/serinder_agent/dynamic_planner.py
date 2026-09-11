"""Graph v2 요청별 TaskPlan 생성기.

기존 라우터가 LLM으로 자연어를 ``IntentPlan``으로 해석한 결과를 받아
Tool-CRAG의 안전한 도구 선택을 적용하고, 결과 의존성을 명시한 ``TaskPlan``으로
변환한다. Provider 장애 때 Graph v1 fallback을 몰래 호출하지 않는다.
"""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from .crag import (
    ToolCandidateValidation,
    infer_tool_candidates,
    select_tools,
    validate_tool_candidates,
)
from .models import AgentIntent, IntentPlan, ToolCallSpec, ToolName, ToolOperation
from .plan_validator import PlanValidationResult, validate_task_plan
from .router import supplement_intent_plan
from .task_plan import (
    LLMTaskPlanDecision,
    StepInputBinding,
    StepStatus,
    TaskPlan,
    TaskPlanGenerationRequest,
    TaskStep,
    compile_task_plan,
)


logger = logging.getLogger(__name__)
MAX_EMPTY_CANDIDATE_RECOVERIES = 2


class CandidateRecoveryRequest(BaseModel):
    """빈 toolCandidates를 복구할 때 LLM/테스트 router에 전달하는 문맥."""

    question: str
    intent_plan: IntentPlan = Field(alias="intentPlan")
    conversation_history: list[Any] = Field(default_factory=list, alias="conversationHistory")
    human_reply: str | None = Field(default=None, alias="humanReply")

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class DynamicPlannerRouter(Protocol):
    async def plan(
        self,
        question: str,
        *,
        history: list[Any] | None = None,
        now: datetime | None = None,
    ) -> IntentPlan:
        """LLM 또는 테스트 double이 IntentPlan을 반환한다."""

    async def task_plan(self, request: TaskPlanGenerationRequest) -> LLMTaskPlanDecision:
        """LLM이 단계·의존성·binding을 직접 작성한 계획을 반환한다."""


class TaskPlanningRequest(BaseModel):
    """동적 Planner가 참고할 질문과 대화 문맥."""

    question: str
    request_now: datetime | None = None
    conversation_history: list[Any] = Field(default_factory=list)
    intent_plan: IntentPlan | None = None
    current_plan: TaskPlan | None = None
    feedback: list[str] = Field(default_factory=list)
    human_reply: str | None = None
    candidate_recovery_count: int = Field(default=0, ge=0)


class TaskPlanningResult(BaseModel):
    """Intent·TaskPlan 생성과 검증 결과를 함께 보관한다."""

    status: str
    plan: TaskPlan | None = None
    validation: PlanValidationResult | None = None
    missing_fields: list[str] = Field(default_factory=list)
    reason: str | None = None
    used_v1_fallback: bool = False
    intent_plan: IntentPlan | None = None
    candidate_validation: ToolCandidateValidation | None = None
    candidate_recovery_count: int = 0
    candidate_recovery: dict[str, Any] = Field(default_factory=dict)


class DynamicTaskPlanner:
    """IntentPlan을 받은 뒤 LLM이 직접 작성한 실행 DAG를 검증하는 Planner."""

    def __init__(self, router: DynamicPlannerRouter):
        self.router = router

    async def create_plan(self, request: TaskPlanningRequest) -> TaskPlanningResult:
        """IntentPlan과 TaskPlan을 순서대로 생성하고 구조를 검증한다."""

        try:
            intent_plan = request.intent_plan or await self._intent_plan(request)
            # Graph v2 needs concrete planner boundaries and mutation dates in
            # the TaskPlan prompt. This adapter performs only the already
            # declared DateSpec calendar arithmetic; it never invents a tool,
            # dependency, title, or target query.
            intent_plan = supplement_intent_plan(
                intent_plan,
                request.question,
                now=request.request_now,
            )
        except Exception as exc:
            logger.warning("graph-v2 planner stage=intent failed: %s", type(exc).__name__)
            return TaskPlanningResult(
                status="failed",
                reason="PLANNER_ERROR",
                used_v1_fallback=False,
            )

        candidate_recovery_count = request.candidate_recovery_count
        candidate_recovery: dict[str, Any] = {}
        if not intent_plan.tool_candidates:
            logger.info(
                "agent-route stage=empty-candidates intent=%s question=%s attempt=%s",
                intent_plan.intent.value,
                request.question,
                candidate_recovery_count + 1,
            )
            if intent_plan.intent is AgentIntent.UNSUPPORTED:
                return TaskPlanningResult(
                    status="unsupported",
                    intent_plan=intent_plan,
                    reason="UNSUPPORTED_INTENT",
                    candidate_recovery_count=candidate_recovery_count,
                )
            if candidate_recovery_count >= MAX_EMPTY_CANDIDATE_RECOVERIES:
                logger.warning(
                    "agent-route stage=empty-candidates result=exhausted intent=%s attempts=%s",
                    intent_plan.intent.value,
                    candidate_recovery_count,
                )
                return TaskPlanningResult(
                    status="failed",
                    intent_plan=intent_plan,
                    reason="CANDIDATE_RECOVERY_EXHAUSTED",
                    candidate_recovery_count=candidate_recovery_count,
                    candidate_recovery={"exhausted": True},
                )
            recovered, candidate_recovery = await self._recover_empty_candidates(
                request,
                intent_plan,
            )
            candidate_recovery_count += 1
            if recovered is None or not recovered.tool_candidates:
                missing_fields = _candidate_recovery_fields(intent_plan)
                logger.info(
                    "agent-route stage=recover result=clarify intent=%s missing=%s",
                    intent_plan.intent.value,
                    missing_fields,
                )
                return TaskPlanningResult(
                    status="clarify",
                    intent_plan=intent_plan,
                    reason="도구 후보를 복구하려면 요청 의도를 조금 더 구체적으로 알려 주세요.",
                    missing_fields=missing_fields,
                    candidate_recovery_count=candidate_recovery_count,
                    candidate_recovery=candidate_recovery,
                )
            intent_plan = recovered
            logger.info(
                "agent-route stage=recover selected=%s source=%s",
                intent_plan.tool_candidates,
                candidate_recovery.get("source", "unknown"),
            )

        candidate_validation = validate_tool_candidates(intent_plan)
        logger.info(
            "agent-crag-v2 stage=validate status=%s allowed=%s rejected=%s",
            candidate_validation.status,
            candidate_validation.allowed_tools,
            candidate_validation.rejected_tools,
        )
        if candidate_validation.status != "allow":
            return TaskPlanningResult(
                status=candidate_validation.status,
                intent_plan=intent_plan,
                candidate_validation=candidate_validation,
                reason=candidate_validation.reason,
                candidate_recovery_count=candidate_recovery_count,
                candidate_recovery=candidate_recovery,
            )

        try:
            task_method = getattr(self.router, "task_plan", None)
            if callable(task_method):
                raw_decision = await task_method(self._generation_request(request, intent_plan))
                decision = (
                    raw_decision
                    if isinstance(raw_decision, LLMTaskPlanDecision)
                    else LLMTaskPlanDecision.model_validate(raw_decision)
                )
                plan = _task_plan_from_llm_decision(intent_plan, decision, source="llm")
                logger.info(
                    "agent-task-plan stage=build source=llm planId=%s steps=%s",
                    plan.plan_id,
                    [step.id for step in plan.steps],
                )
            else:
                # Older test doubles and an API-key-less local run use the
                # explicitly labeled compatibility adapter. Production LLM
                # routers always expose task_plan and never enter this branch.
                legacy_decision = select_tools(intent_plan, {"question": request.question})
                plan = _task_plan_from_tool_plan(intent_plan, legacy_decision.tool_plan.calls)
                if legacy_decision.status != "allow":
                    return TaskPlanningResult(
                        status=legacy_decision.status,
                        plan=plan,
                        intent_plan=intent_plan,
                        candidate_validation=candidate_validation,
                        missing_fields=(
                            legacy_decision.missing_fields
                            + legacy_decision.ambiguous_fields
                        ),
                        reason=legacy_decision.reason,
                        candidate_recovery_count=candidate_recovery_count,
                        candidate_recovery=candidate_recovery,
                    )
        except Exception as exc:
            logger.warning("graph-v2 planner stage=task_plan failed: %s", type(exc).__name__)
            return TaskPlanningResult(
                status="failed",
                intent_plan=intent_plan,
                candidate_validation=candidate_validation,
                reason="TASK_PLAN_ERROR",
                used_v1_fallback=False,
                candidate_recovery_count=candidate_recovery_count,
                candidate_recovery=candidate_recovery,
            )

        # 선행 조회 결과로 채울 deferredArgs는 실행 전 관찰 단계까지
        # 기다린다. 루트 단계의 실제 사용자 입력 누락은 그대로 clarify한다.
        validation = validate_task_plan(plan, allow_deferred_inputs=True)
        return TaskPlanningResult(
            status=validation.status,
            plan=plan,
            validation=validation,
            intent_plan=intent_plan,
            candidate_validation=candidate_validation,
            missing_fields=validation.missing_fields,
            reason=validation.issues[0].message if validation.issues else None,
            candidate_recovery_count=candidate_recovery_count,
            candidate_recovery=candidate_recovery,
        )

    async def _recover_empty_candidates(
        self,
        request: TaskPlanningRequest,
        intent_plan: IntentPlan,
    ) -> tuple[IntentPlan | None, dict[str, Any]]:
        """LLM 후보 복구 후 결정적 CRAG 후보 추론으로 좁혀 간다."""

        recovery_request = CandidateRecoveryRequest(
            question=request.question,
            intentPlan=intent_plan,
            conversationHistory=request.conversation_history,
            humanReply=request.human_reply,
        )
        recover_method = getattr(self.router, "recover_tool_candidates", None)
        if callable(recover_method):
            try:
                raw = await recover_method(recovery_request)
                recovered = _coerce_recovered_intent_plan(intent_plan, raw)
                if recovered is not None and recovered.tool_candidates:
                    return recovered, {"source": "llm", "attempted": True}
            except Exception as exc:
                logger.warning(
                    "agent-route stage=recover source=llm result=failed errorType=%s",
                    type(exc).__name__,
                )

        inferred = infer_tool_candidates(intent_plan, request.question)
        if inferred:
            return (
                intent_plan.model_copy(update={"tool_candidates": inferred}),
                {"source": "crag", "attempted": callable(recover_method)},
            )
        return None, {"source": "hitl", "attempted": callable(recover_method)}

    async def repair_plan(
        self,
        request: TaskPlanningRequest,
        plan: TaskPlan,
        validation: PlanValidationResult | None,
        feedback: list[str] | None = None,
    ) -> TaskPlanningResult:
        """Validator/Judge 피드백을 반영해 계획을 한 번만 다시 만든다.

        별도 ``repair_plan`` API를 제공하는 라우터는 해당 메서드를 사용하고,
        일반 라우터는 원 질문·현재 계획·오류를 포함한 재계획 프롬프트로
        같은 structured-output 경로를 호출한다. Graph v1 fallback으로
        우회하지 않는 것이 이 메서드의 중요한 계약이다.
        """

        issues = list(feedback or [])
        if validation is not None:
            issues.extend(issue.message for issue in validation.issues)
        intent_plan = request.intent_plan or _intent_plan_from_task_plan(plan)
        intent_plan = supplement_intent_plan(
            intent_plan,
            request.question,
            now=request.request_now,
        )
        repair_question = request.question
        repair_request = request.model_copy(
            update={
                "question": repair_question,
                "intent_plan": intent_plan,
                "current_plan": plan,
                "feedback": issues,
            }
        )
        try:
            task_method = getattr(self.router, "task_plan", None)
            if callable(task_method):
                raw = await task_method(self._generation_request(repair_request, intent_plan))
                decision = (
                    raw
                    if isinstance(raw, LLMTaskPlanDecision)
                    else LLMTaskPlanDecision.model_validate(raw)
                )
                repaired = _task_plan_from_llm_decision(intent_plan, decision, source="llm_repair")
            else:
                # Compatibility only: a pre-v2 test router can still return an
                # IntentPlan, but this path is never used by the real LLM router.
                try:
                    raw = await self.router.plan(
                        repair_question,
                        history=request.conversation_history,
                        now=request.request_now,
                    )
                except TypeError:
                    raw = await self.router.plan(repair_question)
                if not isinstance(raw, IntentPlan):
                    raw = IntentPlan.model_validate(raw)
                legacy_decision = select_tools(raw, {"question": repair_question})
                repaired = _task_plan_from_tool_plan(raw, legacy_decision.tool_plan.calls).model_copy(
                    update={"source": "llm_repair"}
                )
                if legacy_decision.status != "allow":
                    return TaskPlanningResult(
                        status=legacy_decision.status,
                        plan=repaired,
                        intent_plan=raw,
                        missing_fields=(
                            legacy_decision.missing_fields
                            + legacy_decision.ambiguous_fields
                        ),
                        reason=legacy_decision.reason,
                    )
        except Exception as exc:
            logger.warning("graph-v2 planner repair failed: %s", type(exc).__name__)
            return TaskPlanningResult(
                status="failed",
                intent_plan=intent_plan,
                reason="PLANNER_REPAIR_ERROR",
            )
        repaired_validation = validate_task_plan(repaired, allow_deferred_inputs=True)
        return TaskPlanningResult(
            status=repaired_validation.status,
            plan=repaired,
            validation=repaired_validation,
            intent_plan=intent_plan,
            missing_fields=repaired_validation.missing_fields,
            reason=(
                repaired_validation.issues[0].message
                if repaired_validation.issues
                else None
            ),
        )

    async def _intent_plan(self, request: TaskPlanningRequest) -> IntentPlan:
        """구형·신형 router의 plan signature를 모두 지원한다."""

        try:
            raw = await self.router.plan(
                request.question,
                history=request.conversation_history,
                now=request.request_now,
            )
        except TypeError:
            raw = await self.router.plan(request.question)
        return raw if isinstance(raw, IntentPlan) else IntentPlan.model_validate(raw)

    def _generation_request(
        self,
        request: TaskPlanningRequest,
        intent_plan: IntentPlan,
    ) -> TaskPlanGenerationRequest:
        """LLM TaskPlan에 원문·IntentPlan·복구 문맥을 전달한다."""

        return TaskPlanGenerationRequest(
            question=request.question,
            intentPlan=intent_plan,
            conversationHistory=request.conversation_history,
            requestNow=request.request_now,
            currentPlan=request.current_plan,
            feedback=request.feedback,
        )


def _task_plan_from_llm_decision(
    intent_plan: IntentPlan,
    decision: LLMTaskPlanDecision,
    *,
    source: str,
) -> TaskPlan:
    """LLM 선언을 실행 상태가 붙은 내부 TaskPlan으로 옮긴다.

    이 변환은 모델의 필드를 그대로 복사할 뿐, 누락된 의존성·binding·인자나
    승인 플래그를 추정해 추가하지 않는다. 그런 오류는 Validator가 보고한다.
    """

    compiled = compile_task_plan(decision, source=source)
    if not compiled.goal:
        return compiled.model_copy(update={"goal": intent_plan.intent.value})
    return compiled


def _coerce_recovered_intent_plan(
    current: IntentPlan,
    raw: Any,
) -> IntentPlan | None:
    """router hook의 IntentPlan·route dict·후보 dict를 하나로 맞춘다."""

    if isinstance(raw, IntentPlan):
        recovered = raw
    elif isinstance(raw, dict):
        if "intent" in raw:
            try:
                recovered = IntentPlan.model_validate(raw)
            except Exception:
                return None
        else:
            candidates = raw.get("toolCandidates", raw.get("tool_candidates"))
            if isinstance(candidates, list):
                recovered = current.model_copy(update={"tool_candidates": candidates})
            else:
                return None
    elif isinstance(raw, list):
        recovered = current.model_copy(update={"tool_candidates": raw})
    else:
        return None

    if recovered.intent is not current.intent:
        # Candidate recovery may refine slots from a HITL reply, but it must
        # not turn a delete/update request into a create request.
        logger.warning(
            "agent-route stage=recover result=semantic-mismatch expected=%s received=%s",
            current.intent.value,
            recovered.intent.value,
        )
        recovered = current.model_copy(
            update={
                "tool_candidates": list(recovered.tool_candidates),
                "slots": {**current.slots, **recovered.slots},
                "date_spec": recovered.date_spec or current.date_spec,
                "constraints": {**current.constraints, **recovered.constraints},
                "confidence": (
                    recovered.confidence
                    if recovered.confidence is not None
                    else current.confidence
                ),
            }
        )
    return recovered


def _candidate_recovery_fields(plan: IntentPlan) -> list[str]:
    """후보 복구가 불가능할 때 자연어 HITL에 사용할 최소 단서 목록."""

    if plan.intent in {AgentIntent.NOTICE_SEARCH, AgentIntent.NOTICE_DETAIL}:
        return ["공지 주제나 제목"]
    if plan.intent in {AgentIntent.TODO_UPDATE, AgentIntent.TODO_DELETE, AgentIntent.SCHEDULE_MUTATION}:
        return ["대상 Todo 제목이나 과목"]
    if plan.intent is AgentIntent.TODO_CREATE:
        return ["Todo 제목"]
    return ["요청할 학업 도우미 작업"]


def _intent_plan_from_task_plan(plan: TaskPlan) -> IntentPlan:
    """구형 router 호환 repair에 필요한 최소 IntentPlan을 복원한다."""

    try:
        intent = AgentIntent(plan.goal)
    except ValueError:
        intent = AgentIntent.UNSUPPORTED
    operation = next(
        (
            step.operation
            for step in plan.steps
            if step.tool in {ToolName.TODO_MUTATION, ToolName.SCHEDULE_MUTATION}
        ),
        None,
    )
    return IntentPlan(
        intent=intent,
        tool_candidates=list(dict.fromkeys(step.tool.value for step in plan.steps)),
        operation=operation,
        source="llm",
    )


def _task_plan_from_tool_plan(intent_plan: IntentPlan, calls: list[ToolCallSpec]) -> TaskPlan:
    """Tool-CRAG 호출 목록을 명시적인 단계 DAG로 변환한다."""

    candidates = [call.tool.value for call in calls]
    steps: list[TaskStep] = []
    counters: dict[str, int] = {}
    call_ids: dict[str, str] = {}
    for call in calls:
        base = _step_base_id(call)
        index = counters.get(base, 0)
        counters[base] = index + 1
        step_id = base if index == 0 else f"{base}_{index + 1}"
        call_ids[call.tool.value] = step_id
        args = _task_step_args(call)
        bindings: list[StepInputBinding] = []
        for dependency in call.depends_on:
            source_id = call_ids.get(dependency, _step_base_id_for_tool(dependency))
            _add_dependency_binding(call, args, bindings, dependency, source_id)
        requires_approval = call.tool in {ToolName.TODO_MUTATION, ToolName.SCHEDULE_MUTATION}
        output_keys = _output_keys(call)
        steps.append(
            TaskStep(
                id=step_id,
                tool=call.tool,
                operation=call.operation,
                args=args,
                depends_on=[call_ids.get(dep, _step_base_id_for_tool(dep)) for dep in call.depends_on],
                input_bindings=bindings,
                output_keys=output_keys,
                requires_approval=requires_approval,
            )
        )

    return TaskPlan(
        goal=intent_plan.intent.value,
        summary=f"{intent_plan.intent.value}: {', '.join(candidates)}",
        steps=steps,
        confidence=float(intent_plan.confidence or 0.5),
        source=intent_plan.source if intent_plan.source in {"llm", "fallback"} else "llm_repair",
    )


def _step_base_id(call: ToolCallSpec) -> str:
    return {
        ToolName.ACADEMIC_SEARCH: "search_notice",
        ToolName.ACADEMIC_DETAIL: "read_notice",
        ToolName.PLANNER_QUERY: "query_planner",
        ToolName.DEADLINE_SUMMARY: "summarize_deadlines",
        ToolName.SCHEDULE_ANALYSIS: "analyze_schedule",
        ToolName.TODO_RESOLVE: "resolve_todo",
        ToolName.TODO_MUTATION: f"{call.operation.value}_todo",
        ToolName.SCHEDULE_MUTATION: f"{call.operation.value}_schedule",
    }.get(call.tool, call.tool.value)


def _step_base_id_for_tool(tool: str) -> str:
    return {
        ToolName.ACADEMIC_SEARCH.value: "search_notice",
        ToolName.PLANNER_QUERY.value: "query_planner",
        ToolName.TODO_RESOLVE.value: "resolve_todo",
        ToolName.TODO_MUTATION.value: "create_todo",
    }.get(tool, tool)


def _add_dependency_binding(
    call: ToolCallSpec,
    args: dict[str, Any],
    bindings: list[StepInputBinding],
    dependency: str,
    source_id: str,
) -> None:
    """도구별 결과 의존 인자를 표준 output path로 선언한다."""

    if call.tool is ToolName.ACADEMIC_DETAIL and dependency == ToolName.ACADEMIC_SEARCH.value:
        if args.get("noticeId") == "__pending_notice_id__":
            args.pop("noticeId", None)
        if not args.get("noticeId") and not args.get("externalId"):
            bindings.append(StepInputBinding(targetArg="noticeId", sourceStepId=source_id, sourcePath="selectedNotice.id"))
    elif call.tool in {ToolName.DEADLINE_SUMMARY, ToolName.SCHEDULE_ANALYSIS} and dependency == ToolName.PLANNER_QUERY.value:
        args.pop("plannerData", None)
        bindings.append(StepInputBinding(targetArg="plannerData", sourceStepId=source_id, sourcePath="plannerData"))
    elif call.tool is ToolName.SCHEDULE_MUTATION and dependency == ToolName.TODO_MUTATION.value:
        args.pop("todoId", None)
        bindings.append(StepInputBinding(targetArg="todoId", sourceStepId=source_id, sourcePath="todo.id"))
    elif call.tool is ToolName.TODO_MUTATION and dependency == ToolName.TODO_RESOLVE.value:
        args.pop("itemId", None)
        bindings.append(StepInputBinding(targetArg="itemId", sourceStepId=source_id, sourcePath="selectedTodo.id"))
    elif call.tool is ToolName.SCHEDULE_MUTATION and dependency == ToolName.TODO_RESOLVE.value:
        args.pop("todoId", None)
        bindings.append(StepInputBinding(targetArg="todoId", sourceStepId=source_id, sourcePath="selectedTodo.id"))


def _output_keys(call: ToolCallSpec) -> list[str]:
    """기본 output 계약을 TaskStep에 복사한다."""

    from .contracts import TOOL_CONTRACTS

    contract = TOOL_CONTRACTS.get(call.tool)
    if contract is None:
        return []
    return list(contract.output_fields_by_operation.get(call.operation, ()))


def _task_step_args(call: ToolCallSpec) -> dict[str, Any]:
    """CRAG slot 묶음에서 해당 operation 입력만 TaskStep에 남긴다."""

    source = dict(call.args)
    if call.tool in {ToolName.ACADEMIC_LIST, ToolName.SYNC_STATUS}:
        return {}
    if call.tool is ToolName.ACADEMIC_SEARCH:
        return {key: source[key] for key in ("query", "courseId", "dateFrom", "dateTo", "topK") if key in source}
    if call.tool is ToolName.ACADEMIC_DETAIL:
        return {
            key: source[key]
            for key in ("noticeId", "externalId")
            if key in source and source[key] not in {None, "", "__pending_notice_id__"}
        }
    if call.tool is ToolName.COURSE_CONTEXT:
        return {key: source[key] for key in ("courseId", "courseName") if key in source}
    if call.tool is ToolName.TODO_RESOLVE:
        return {
            key: source[key]
            for key in (
                "query", "targetQuery", "titleHint", "subjectHint", "dateHint",
                "folderHint", "itemId", "topK",
            )
            if key in source
        }
    if call.tool is ToolName.PLANNER_QUERY:
        return {
            key: source[key]
            for key in ("question", "from", "to", "fromDate", "toDate", "includeCompleted", "courseIds", "todoQuery")
            if key in source
        }
    if call.tool in {ToolName.DEADLINE_SUMMARY, ToolName.SCHEDULE_ANALYSIS}:
        return {
            key: source[key]
            for key in ("plannerData", "from", "to", "fromDate", "toDate", "includeCompleted", "workingHours", "minSlotMinutes")
            if key in source
        }
    if call.tool is ToolName.TODO_MUTATION:
        return {
            key: source[key]
            for key in (
                "title", "itemId", "subject", "dueDate", "endsAt", "allDay",
                "color", "important", "folderId", "completed",
            )
            if key in source and source[key] != "__pending_todo_id__"
        }
    if call.tool is ToolName.SCHEDULE_MUTATION:
        return {
            key: source[key]
            for key in ("todoId", "date", "start", "duration", "folderId", "displayOrder")
            if key in source and source[key] not in {None, "__pending_todo_id__"}
        }
    return source


__all__ = [
    "CandidateRecoveryRequest",
    "DynamicTaskPlanner",
    "MAX_EMPTY_CANDIDATE_RECOVERIES",
    "TaskPlanningRequest",
    "TaskPlanningResult",
]
