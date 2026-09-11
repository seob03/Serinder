"""Graph v2 TaskPlan의 결정적 구조·계약 검증기.

LLM이 만든 계획을 그대로 실행하지 않고, 도구 계약·필드·DAG·결과 binding을
코드로 검사한다. 이 모듈은 자연어를 해석하지 않으며 누락 값을 임의로
추정하거나 operation을 create로 바꾸지 않는다.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, Literal

from pydantic import BaseModel, Field

from .contracts import (
    TOOL_CONTRACTS,
    input_model_for,
    resolve_public_output_path,
    validate_tool_call,
)
from .models import ToolCallSpec
from .task_plan import TaskPlan, TaskStep


# LLM이 무한히 큰 DAG를 반환해 실행·승인 화면을 점유하지 않도록 하는
# 결정적 안전 한도다. 초과 시 계획을 자르지 않고 repair/clarify로 보낸다.
MAX_TASK_STEPS = 12
MAX_DEPENDENCIES_PER_STEP = 8
MAX_INPUT_BINDINGS = 24

_LEGACY_OUTPUT_KEYS: dict[tuple[str, str], set[str]] = {
    ("academic_list", "list"): {"notices"},
    ("academic_search", "search"): {"notices"},
    ("planner_query", "query"): {"unplacedTodos", "library"},
    ("schedule_analysis", "analyze"): {"freeSlots"},
    ("todo_mutation", "delete"): {"deletedTodoId"},
}


class PlanValidationIssue(BaseModel):
    """계획 검증에서 발견한 하나의 문제."""

    code: str
    message: str
    step_id: str | None = None
    field: str | None = None
    severity: Literal["warning", "error"] = "error"


class PlanValidationResult(BaseModel):
    """Graph v2가 실행 여부를 결정할 검증 결과."""

    status: Literal["allow", "clarify", "deny"]
    plan: TaskPlan
    issues: list[PlanValidationIssue] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)


def validate_task_plan(
    plan: TaskPlan,
    *,
    allow_deferred_inputs: bool = False,
) -> PlanValidationResult:
    """TaskPlan을 실행 전에 검사하고 allow/clarify/deny를 반환한다."""

    issues: list[PlanValidationIssue] = []
    missing_fields: list[str] = []
    step_map: dict[str, TaskStep] = {}

    if not plan.steps:
        issues.append(PlanValidationIssue(code="empty_plan", message="실행 단계가 없습니다."))
    if len(plan.steps) > MAX_TASK_STEPS:
        issues.append(
            PlanValidationIssue(
                code="step_limit_exceeded",
                message=f"실행 단계는 {MAX_TASK_STEPS}개까지 허용됩니다.",
            )
        )
    binding_count = sum(len(step.input_bindings) for step in plan.steps)
    if binding_count > MAX_INPUT_BINDINGS:
        issues.append(
            PlanValidationIssue(
                code="binding_limit_exceeded",
                message=f"결과 binding은 {MAX_INPUT_BINDINGS}개까지 허용됩니다.",
            )
        )

    for step in plan.steps:
        if len(step.depends_on) > MAX_DEPENDENCIES_PER_STEP:
            issues.append(
                PlanValidationIssue(
                    code="dependency_limit_exceeded",
                    message=f"한 단계의 선행 단계는 {MAX_DEPENDENCIES_PER_STEP}개까지 허용됩니다.",
                    step_id=step.id,
                    field="dependsOn",
                )
            )
        if not step.id.strip():
            issues.append(PlanValidationIssue(code="empty_step_id", message="단계 ID가 비어 있습니다."))
            continue
        if step.id in step_map:
            issues.append(
                PlanValidationIssue(
                    code="duplicate_step_id",
                    message=f"단계 ID가 중복됩니다: {step.id}",
                    step_id=step.id,
                )
            )
        else:
            step_map[step.id] = step

        contract = TOOL_CONTRACTS.get(step.tool)
        if contract is None or step.operation not in contract.required_fields_by_operation:
            issues.append(
                PlanValidationIssue(
                    code="unsupported_tool_operation",
                    message=f"허용되지 않은 도구 작업입니다: {step.tool.value}.{step.operation.value}",
                    step_id=step.id,
                )
            )
            continue

        supported_outputs = set(
            (contract.output_fields_by_operation or {}).get(step.operation, ())
        )
        supported_outputs.update(_LEGACY_OUTPUT_KEYS.get((step.tool.value, step.operation.value), set()))
        for output_key in step.output_keys:
            if output_key not in supported_outputs:
                issues.append(
                    PlanValidationIssue(
                        code="unknown_output_key",
                        message=f"도구가 반환하지 않는 output key입니다: {output_key}",
                        step_id=step.id,
                        field="outputKeys",
                    )
                )

        if not contract.read_only and not step.requires_approval:
            issues.append(
                PlanValidationIssue(
                    code="mutation_requires_approval",
                    message="변경 단계는 사용자 승인이 필요합니다.",
                    step_id=step.id,
                    field="requiresApproval",
                )
            )

        binding_targets = {binding.target_arg for binding in step.input_bindings}
        input_model = input_model_for(step.tool, step.operation)
        input_fields = _input_field_names(input_model)
        for arg_name in step.args:
            if arg_name.startswith("_"):
                continue
            if input_model is not None and arg_name not in input_fields:
                issues.append(
                    PlanValidationIssue(
                        code="invalid_input",
                        message=f"도구 입력 모델에 없는 필드입니다: {arg_name}",
                        step_id=step.id,
                        field=arg_name,
                    )
                )
        for target_arg in binding_targets:
            if input_model is not None and target_arg not in input_fields:
                issues.append(
                    PlanValidationIssue(
                        code="binding_target_not_in_input",
                        message=f"대상 도구 입력 모델에 없는 binding 필드입니다: {target_arg}",
                        step_id=step.id,
                        field=target_arg,
                    )
                )
        # ToolCallSpec is reused only for the existing field-level contract
        # validator; bindings are considered supplied inputs at this stage.
        spec = ToolCallSpec(
            tool=step.tool,
            operation=step.operation,
            args={key: value for key, value in step.args.items() if value is not None},
            depends_on=list(step.depends_on),
        )
        validation = validate_tool_call(spec)
        for field in validation.missing_fields:
            deferred = (
                allow_deferred_inputs
                and bool(step.depends_on)
                and _deferred_satisfies(field, set(step.deferred_args))
            )
            if not _binding_satisfies(field, binding_targets) and not deferred:
                missing_fields.append(f"{step.id}.{field}")

        if validation.missing_fields and all(
            _binding_satisfies(field, binding_targets) for field in validation.missing_fields
        ):
            # The input is intentionally supplied by an ancestor at runtime.
            pass
        elif not validation.allowed and not validation.missing_fields:
            issues.append(
                PlanValidationIssue(
                    code="invalid_tool_contract",
                    message=validation.reason or "도구 계약을 통과하지 못했습니다.",
                    step_id=step.id,
                )
            )

    known_ids = set(step_map)
    for step in plan.steps:
        for dependency in step.depends_on:
            if dependency not in known_ids:
                issues.append(
                    PlanValidationIssue(
                        code="unknown_dependency",
                        message=f"존재하지 않는 선행 단계입니다: {dependency}",
                        step_id=step.id,
                        field="dependsOn",
                    )
                )

        for binding in step.input_bindings:
            if binding.source_step_id not in known_ids:
                issues.append(
                    PlanValidationIssue(
                        code="unknown_binding_source",
                        message=f"binding 원본 단계가 없습니다: {binding.source_step_id}",
                        step_id=step.id,
                        field="inputBindings",
                    )
                )
                continue
            if binding.source_step_id not in step.depends_on:
                issues.append(
                    PlanValidationIssue(
                        code="binding_not_dependency",
                        message="결과 binding 원본은 선행 단계로 선언해야 합니다.",
                        step_id=step.id,
                        field="inputBindings",
                    )
                )
            source = step_map[binding.source_step_id]
            source_contract = TOOL_CONTRACTS.get(source.tool)
            declared = set(source.output_keys)
            supported = set()
            if source_contract is not None:
                supported.update(
                    (source_contract.output_fields_by_operation or {}).get(source.operation, ())
                )
                supported.update(
                    _LEGACY_OUTPUT_KEYS.get((source.tool.value, source.operation.value), set())
                )
            if resolve_public_output_path(source.tool, source.operation, binding.source_path) is None and binding.source_path not in supported:
                issues.append(
                    PlanValidationIssue(
                        code="unknown_output_binding",
                        message=f"선행 단계가 출력하지 않는 경로입니다: {binding.source_path}",
                        step_id=step.id,
                        field="inputBindings",
                    )
                )
            elif binding.source_path not in declared:
                issues.append(
                    PlanValidationIssue(
                        code="binding_output_not_declared",
                        message=f"binding에 사용할 output key를 선행 단계 outputKeys에 선언해야 합니다: {binding.source_path}",
                        step_id=step.id,
                        field="inputBindings",
                    )
                )

    if _has_cycle(plan.steps):
        issues.append(PlanValidationIssue(code="dependency_cycle", message="단계 의존성에 순환이 있습니다."))

    missing_fields = list(dict.fromkeys(missing_fields))
    hard_errors = [issue for issue in issues if issue.severity == "error"]
    if hard_errors:
        # Missing contract fields are recoverable through HITL; all other
        # structural errors must stop execution before any tool is called.
        structural = [
            issue
            for issue in hard_errors
            if issue.code not in {"invalid_tool_contract"}
        ]
        status: Literal["allow", "clarify", "deny"] = "clarify" if missing_fields and not structural else "deny"
    elif missing_fields:
        status = "clarify"
    else:
        status = "allow"

    return PlanValidationResult(
        status=status,
        plan=plan,
        issues=issues,
        missing_fields=missing_fields,
    )


def _input_field_names(model: type[BaseModel] | None) -> set[str]:
    """Pydantic field name·alias를 binding target 비교용 set으로 만든다."""

    if model is None:
        return set()
    names: set[str] = set()
    for name, field in model.model_fields.items():
        names.add(name)
        if field.alias:
            names.add(field.alias)
        validation_alias = field.validation_alias
        choices = getattr(validation_alias, "choices", None)
        if choices:
            names.update(str(choice) for choice in choices)
        elif isinstance(validation_alias, str):
            names.add(validation_alias)
    return names


def _binding_satisfies(required_field: str, binding_targets: set[str]) -> bool:
    """복수 대안 필드 요구도 하나의 적절한 binding으로 충족한다."""

    alternatives = [part.strip() for part in required_field.split(" or ")]
    return any(candidate in binding_targets for candidate in alternatives)


def _deferred_satisfies(required_field: str, deferred_args: set[str]) -> bool:
    """선행 결과 뒤 채울 대안 필드가 deferredArgs에 선언됐는지 확인한다."""

    alternatives = [part.strip() for part in required_field.split(" or ")]
    return any(candidate in deferred_args for candidate in alternatives)


def _has_cycle(steps: list[TaskStep]) -> bool:
    """Kahn 알고리즘으로 dependency cycle을 확인한다."""

    ids = {step.id for step in steps}
    indegree = {step.id: 0 for step in steps}
    children: dict[str, list[str]] = defaultdict(list)
    for step in steps:
        for dependency in step.depends_on:
            if dependency in ids:
                indegree[step.id] += 1
                children[dependency].append(step.id)
    queue = deque(step_id for step_id, degree in indegree.items() if degree == 0)
    visited = 0
    while queue:
        current = queue.popleft()
        visited += 1
        for child in children[current]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    return visited != len(steps)


__all__ = [
    "MAX_DEPENDENCIES_PER_STEP",
    "MAX_INPUT_BINDINGS",
    "MAX_TASK_STEPS",
    "PlanValidationIssue",
    "PlanValidationResult",
    "validate_task_plan",
]
