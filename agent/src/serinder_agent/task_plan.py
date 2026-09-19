"""Graph v2가 사용하는 요청별 실행 계획 모델.

Graph v1의 ``ToolPlan``은 도구 호출 목록에 집중한다. Graph v2는 호출 사이의
결과 의존성·상태·승인 여부까지 체크포인트에 저장해야 하므로 별도 모델을
사용한다. 자연어 해석은 Planner가 담당하고, 의미·계약 검증은 별도 모듈이
담당한다.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
import uuid
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StrictStr, TypeAdapter, model_validator

from .contracts import (
    AcademicDetailInput,
    AcademicListInput,
    AcademicSearchInput,
    CourseContextInput,
    DeadlineSummaryInput,
    PlannerQueryInput,
    ScheduleAnalysisInput,
    ScheduleMoveInput,
    SchedulePlaceInput,
    ScheduleRemoveInput,
    ScheduleResizeInput,
    SyncStatusInput,
    TodoCreateInput,
    TodoDeleteInput,
    TodoResolveInput,
    TodoUpdateInput,
)
from .models import IntentPlan, ToolName, ToolOperation


class StepStatus(StrEnum):
    """실행 루프에서 한 계획 단계가 가질 수 있는 상태."""

    PENDING = "pending"
    READY = "ready"
    WAITING_FOR_INPUT = "waiting_for_input"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"


class StepInputBinding(BaseModel):
    """앞선 단계 결과를 현재 단계 인자에 연결하는 선언."""

    target_arg: str = Field(min_length=1, alias="targetArg")
    source_step_id: str = Field(min_length=1, alias="sourceStepId")
    source_path: str = Field(min_length=1, alias="sourcePath")

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class TaskPlanStepDecision(BaseModel):
    """LLM이 생성하는 한 단계의 선언.

    실행 상태는 LLM이 알 수 없으므로 포함하지 않는다. Graph v2가 이 선언을
    ``TaskStep``으로 옮길 때만 ``pending`` 상태를 부여한다.
    """

    id: str
    tool: ToolName
    operation: ToolOperation
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list, alias="dependsOn")
    input_bindings: list[StepInputBinding] = Field(
        default_factory=list,
        alias="inputBindings",
    )
    output_keys: list[str] = Field(default_factory=list, alias="outputKeys")
    # 선행 조회 결과를 본 뒤 Observer가 채울 인자다. 단순 누락과 구분해
    # 초기 계획 검증이 사용자에게 너무 일찍 묻지 않도록 한다.
    deferred_args: list[str] = Field(default_factory=list, alias="deferredArgs")
    requires_approval: bool = Field(default=False, alias="requiresApproval")

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class TypedTaskPlanStep(BaseModel):
    """Typed step의 공통 DAG·HITL metadata."""

    id: str = Field(min_length=1)
    depends_on: list[str] = Field(default_factory=list, alias="dependsOn")
    input_bindings: list[StepInputBinding] = Field(default_factory=list, alias="inputBindings")
    deferred_args: list[str] = Field(default_factory=list, alias="deferredArgs")
    requires_approval: bool = Field(default=False, alias="requiresApproval")

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class _PlannerAcademicSearchInput(AcademicSearchInput):
    """TaskPlan 생성 중에는 query 누락을 Validator/HITL로 넘긴다."""

    query: StrictStr | None = Field(default=None, min_length=1, max_length=200)


class _PlannerTodoCreateInput(TodoCreateInput):
    """TaskPlan 생성 중에는 title 누락을 Validator/HITL로 넘긴다."""

    title: StrictStr | None = Field(default=None, min_length=1, max_length=200)


class AcademicListStep(TypedTaskPlanStep):
    kind: Literal["academic_list"]
    args: AcademicListInput = Field(default_factory=AcademicListInput)


class AcademicSearchStep(TypedTaskPlanStep):
    kind: Literal["academic_search"]
    args: _PlannerAcademicSearchInput


class AcademicDetailStep(TypedTaskPlanStep):
    kind: Literal["academic_detail"]
    args: AcademicDetailInput = Field(default_factory=AcademicDetailInput)


class CourseContextStep(TypedTaskPlanStep):
    kind: Literal["course_context"]
    args: CourseContextInput = Field(default_factory=CourseContextInput)


class PlannerQueryStep(TypedTaskPlanStep):
    kind: Literal["planner_query"]
    args: PlannerQueryInput = Field(default_factory=PlannerQueryInput)


class DeadlineSummaryStep(TypedTaskPlanStep):
    kind: Literal["deadline_summary"]
    args: DeadlineSummaryInput = Field(default_factory=DeadlineSummaryInput)


class ScheduleAnalysisStep(TypedTaskPlanStep):
    kind: Literal["schedule_analysis"]
    args: ScheduleAnalysisInput = Field(default_factory=ScheduleAnalysisInput)


class SyncStatusStep(TypedTaskPlanStep):
    kind: Literal["sync_status"]
    args: SyncStatusInput = Field(default_factory=SyncStatusInput)


class TodoResolveStep(TypedTaskPlanStep):
    kind: Literal["todo_resolve"]
    args: TodoResolveInput = Field(default_factory=TodoResolveInput)


class TodoCreateStep(TypedTaskPlanStep):
    kind: Literal["todo_create"]
    args: _PlannerTodoCreateInput


class TodoUpdateStep(TypedTaskPlanStep):
    kind: Literal["todo_update"]
    args: TodoUpdateInput = Field(default_factory=TodoUpdateInput)


class TodoDeleteStep(TypedTaskPlanStep):
    kind: Literal["todo_delete"]
    args: TodoDeleteInput = Field(default_factory=TodoDeleteInput)


class SchedulePlaceStep(TypedTaskPlanStep):
    kind: Literal["schedule_place"]
    args: SchedulePlaceInput = Field(default_factory=SchedulePlaceInput)


class ScheduleMoveStep(TypedTaskPlanStep):
    kind: Literal["schedule_move"]
    args: ScheduleMoveInput = Field(default_factory=ScheduleMoveInput)


class ScheduleResizeStep(TypedTaskPlanStep):
    kind: Literal["schedule_resize"]
    args: ScheduleResizeInput = Field(default_factory=ScheduleResizeInput)


class ScheduleRemoveStep(TypedTaskPlanStep):
    kind: Literal["schedule_remove"]
    args: ScheduleRemoveInput = Field(default_factory=ScheduleRemoveInput)


TaskPlanStep = Annotated[
    Union[
        AcademicListStep,
        AcademicSearchStep,
        AcademicDetailStep,
        CourseContextStep,
        PlannerQueryStep,
        DeadlineSummaryStep,
        ScheduleAnalysisStep,
        SyncStatusStep,
        TodoResolveStep,
        TodoCreateStep,
        TodoUpdateStep,
        TodoDeleteStep,
        SchedulePlaceStep,
        ScheduleMoveStep,
        ScheduleResizeStep,
        ScheduleRemoveStep,
    ],
    Field(discriminator="kind"),
]

task_plan_step_adapter = TypeAdapter(TaskPlanStep)


class LLMTaskPlanDecision(BaseModel):
    """LLM이 직접 작성한 실행 DAG의 구조화 출력."""

    goal: str
    summary: str
    confidence: float = Field(ge=0.0, le=1.0)
    steps: list[TaskPlanStep] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_steps(cls, value: Any) -> Any:
        """기존 fixture/test double 입력을 typed union으로 한 번 변환한다."""

        if not isinstance(value, dict):
            return value
        steps = value.get("steps") or []
        normalized: list[Any] = []
        for step in steps:
            raw = step.model_dump(mode="python", by_alias=True) if isinstance(step, BaseModel) else dict(step)
            if "kind" in raw:
                legacy_tool = raw.get("tool")
                legacy_operation = raw.get("operation")
                if legacy_tool is not None and legacy_operation is not None:
                    expected_kind = _legacy_kind(str(legacy_tool), str(legacy_operation))
                    if expected_kind != str(raw["kind"]):
                        raise ValueError(
                            f"typed step kind does not match legacy tool/operation: {raw['kind']} != {expected_kind}"
                        )
                # Structured-output models may echo the old runtime metadata
                # alongside the v2 discriminator. The compiler remains the
                # single source of truth for these derived fields.
                raw = {
                    key: item
                    for key, item in raw.items()
                    if key not in {"tool", "operation", "outputKeys", "output_keys"}
                }
                normalized.append(raw)
                continue
            tool = str(raw.get("tool", ""))
            operation = str(raw.get("operation", ""))
            _validate_legacy_output_keys(tool, operation, raw)
            kind = _legacy_kind(tool, operation)
            normalized.append(
                {
                    "kind": kind,
                    "id": raw.get("id"),
                    "args": raw.get("args") or {},
                    "dependsOn": raw.get("dependsOn", raw.get("depends_on", [])),
                    "inputBindings": raw.get("inputBindings", raw.get("input_bindings", [])),
                    "deferredArgs": raw.get("deferredArgs", raw.get("deferred_args", [])),
                    "requiresApproval": raw.get("requiresApproval", raw.get("requires_approval", False)),
                }
            )
        return {**value, "steps": normalized}


class TaskPlanGenerationRequest(BaseModel):
    """TaskPlan LLM에 전달하는 원문·IntentPlan·복구 문맥."""

    question: str
    intent_plan: IntentPlan = Field(alias="intentPlan")
    conversation_history: list[Any] = Field(
        default_factory=list,
        alias="conversationHistory",
    )
    request_now: datetime | None = Field(default=None, alias="requestNow")
    current_plan: "TaskPlan | None" = Field(default=None, alias="currentPlan")
    feedback: list[str] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


class TaskStep(BaseModel):
    """하나의 고정 도구 호출과 그 실행 의존성."""

    id: str
    tool: ToolName
    operation: ToolOperation
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list, alias="dependsOn")
    input_bindings: list[StepInputBinding] = Field(default_factory=list, alias="inputBindings")
    output_keys: list[str] = Field(default_factory=list, alias="outputKeys")
    deferred_args: list[str] = Field(default_factory=list, alias="deferredArgs")
    requires_approval: bool = Field(default=False, alias="requiresApproval")
    status: StepStatus = StepStatus.PENDING

    model_config = ConfigDict(populate_by_name=True)


class TaskPlan(BaseModel):
    """LLM Planner가 요청 하나에 대해 만든 실행 DAG."""

    plan_id: str = Field(default_factory=lambda: uuid.uuid4().hex, alias="planId")
    goal: str
    summary: str
    steps: list[TaskStep]
    confidence: float = Field(ge=0.0, le=1.0)
    source: Literal["llm", "llm_repair", "fallback"]

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


def _legacy_kind(tool: str, operation: str) -> str:
    """구형 tool/operation 선언을 명시적인 v2 step kind로 변환한다."""

    if tool == ToolName.TODO_MUTATION.value:
        return f"todo_{operation}"
    if tool == ToolName.SCHEDULE_MUTATION.value:
        return f"schedule_{operation}"
    return tool


def _validate_legacy_output_keys(tool: str, operation: str, raw: dict[str, Any]) -> None:
    """구형 step 입력에서도 registry 밖의 output path를 차단한다."""

    declared = raw.get("outputKeys", raw.get("output_keys"))
    if not declared:
        return
    from .contracts import TOOL_CONTRACTS

    try:
        contract = TOOL_CONTRACTS[ToolName(tool)]
        supported = set((contract.output_fields_by_operation or {}).get(ToolOperation(operation), ()))
    except (KeyError, ValueError):
        return
    legacy_aliases = {
        (ToolName.ACADEMIC_LIST, ToolOperation.LIST): {"notices"},
        (ToolName.ACADEMIC_SEARCH, ToolOperation.SEARCH): {"notices"},
        (ToolName.PLANNER_QUERY, ToolOperation.QUERY): {"unplacedTodos", "library"},
        (ToolName.SCHEDULE_ANALYSIS, ToolOperation.ANALYZE): {"freeSlots"},
        (ToolName.TODO_MUTATION, ToolOperation.DELETE): {"deletedTodoId"},
    }
    supported.update(legacy_aliases.get((ToolName(tool), ToolOperation(operation)), set()))
    unknown = [str(key) for key in declared if str(key) not in supported]
    if unknown:
        raise ValueError(
            f"unsupported outputKeys for {tool}.{operation}: {', '.join(unknown)}"
        )


def compile_task_step(step: TaskPlanStep) -> TaskStep:
    """typed union 한 건을 현재 Executor가 소비하는 내부 step으로 컴파일한다."""

    from .contracts import TOOL_CONTRACTS

    kind = str(step.kind)
    tool_operation: dict[str, tuple[ToolName, ToolOperation]] = {
        "academic_list": (ToolName.ACADEMIC_LIST, ToolOperation.LIST),
        "academic_search": (ToolName.ACADEMIC_SEARCH, ToolOperation.SEARCH),
        "academic_detail": (ToolName.ACADEMIC_DETAIL, ToolOperation.DETAIL),
        "course_context": (ToolName.COURSE_CONTEXT, ToolOperation.RESOLVE),
        "planner_query": (ToolName.PLANNER_QUERY, ToolOperation.QUERY),
        "deadline_summary": (ToolName.DEADLINE_SUMMARY, ToolOperation.SUMMARIZE),
        "schedule_analysis": (ToolName.SCHEDULE_ANALYSIS, ToolOperation.ANALYZE),
        "sync_status": (ToolName.SYNC_STATUS, ToolOperation.STATUS),
        "todo_resolve": (ToolName.TODO_RESOLVE, ToolOperation.RESOLVE),
        "todo_create": (ToolName.TODO_MUTATION, ToolOperation.CREATE),
        "todo_update": (ToolName.TODO_MUTATION, ToolOperation.UPDATE),
        "todo_delete": (ToolName.TODO_MUTATION, ToolOperation.DELETE),
        "schedule_place": (ToolName.SCHEDULE_MUTATION, ToolOperation.PLACE),
        "schedule_move": (ToolName.SCHEDULE_MUTATION, ToolOperation.MOVE),
        "schedule_resize": (ToolName.SCHEDULE_MUTATION, ToolOperation.RESIZE),
        "schedule_remove": (ToolName.SCHEDULE_MUTATION, ToolOperation.REMOVE),
    }
    tool, operation = tool_operation[kind]
    contract = TOOL_CONTRACTS[tool]
    args = step.args.model_dump(mode="python", by_alias=True, exclude_none=True)
    return TaskStep(
        id=step.id,
        tool=tool,
        operation=operation,
        args=args,
        depends_on=list(step.depends_on),
        input_bindings=list(step.input_bindings),
        output_keys=list((contract.output_fields_by_operation or {}).get(operation, ())),
        deferred_args=list(step.deferred_args),
        requires_approval=step.requires_approval,
        status=StepStatus.PENDING,
    )


def compile_task_plan(
    decision: LLMTaskPlanDecision,
    *,
    source: Literal["llm", "llm_repair"],
) -> TaskPlan:
    """LLM typed decision을 실행 상태가 포함된 내부 계획으로 컴파일한다."""

    return TaskPlan(
        goal=decision.goal,
        summary=decision.summary,
        steps=[compile_task_step(step) for step in decision.steps],
        confidence=decision.confidence,
        source=source,
    )


class StepExecutionResult(BaseModel):
    """도구 한 단계의 실행 결과를 상태에 저장하는 공통 envelope."""

    step_id: str = Field(alias="stepId")
    status: Literal["succeeded", "failed", "waiting_for_input"]
    output: dict[str, Any] | None = None
    error_code: str | None = Field(default=None, alias="errorCode")
    error_message: str | None = Field(default=None, alias="errorMessage")
    candidates: list[dict[str, Any]] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


__all__ = [
    "LLMTaskPlanDecision",
    "AcademicDetailStep",
    "AcademicListStep",
    "AcademicSearchStep",
    "CourseContextStep",
    "DeadlineSummaryStep",
    "PlannerQueryStep",
    "ScheduleAnalysisStep",
    "ScheduleMoveStep",
    "SchedulePlaceStep",
    "ScheduleRemoveStep",
    "ScheduleResizeStep",
    "SyncStatusStep",
    "StepExecutionResult",
    "StepInputBinding",
    "StepStatus",
    "TaskPlanStep",
    "TaskPlan",
    "TaskPlanGenerationRequest",
    "TaskPlanStepDecision",
    "TaskStep",
    "TodoCreateStep",
    "TodoDeleteStep",
    "TodoResolveStep",
    "TodoUpdateStep",
    "compile_task_plan",
    "compile_task_step",
    "task_plan_step_adapter",
]
