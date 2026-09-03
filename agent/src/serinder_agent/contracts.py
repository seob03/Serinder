"""Deterministic operation contracts used by Tool-CRAG and HITL validation."""

from dataclasses import dataclass
from typing import Any

from .models import ToolCallSpec, ToolName, ToolOperation, ValidationResult


@dataclass(frozen=True)
class ToolContract:
    """Required fields and safety metadata for one fixed tool."""

    required_fields_by_operation: dict[ToolOperation, tuple[str, ...]]
    read_only: bool
    risk: str


TOOL_CONTRACTS: dict[ToolName, ToolContract] = {
    ToolName.ACADEMIC_LIST: ToolContract(
        required_fields_by_operation={ToolOperation.LIST: ()}, read_only=True, risk="low"
    ),
    ToolName.ACADEMIC_SEARCH: ToolContract(
        required_fields_by_operation={ToolOperation.SEARCH: ("query",)}, read_only=True, risk="low"
    ),
    ToolName.ACADEMIC_DETAIL: ToolContract(
        required_fields_by_operation={ToolOperation.DETAIL: ()}, read_only=True, risk="low"
    ),
    ToolName.COURSE_CONTEXT: ToolContract(
        required_fields_by_operation={ToolOperation.RESOLVE: ("courseId",)}, read_only=True, risk="low"
    ),
    ToolName.PLANNER_QUERY: ToolContract(
        required_fields_by_operation={ToolOperation.QUERY: ("from", "to")}, read_only=True, risk="low"
    ),
    ToolName.DEADLINE_SUMMARY: ToolContract(
        required_fields_by_operation={ToolOperation.SUMMARIZE: ("plannerData", "from", "to")},
        read_only=True,
        risk="low",
    ),
    ToolName.SCHEDULE_ANALYSIS: ToolContract(
        required_fields_by_operation={ToolOperation.ANALYZE: ("plannerData", "from", "to")},
        read_only=True,
        risk="low",
    ),
    ToolName.SYNC_STATUS: ToolContract(
        required_fields_by_operation={ToolOperation.STATUS: ()}, read_only=True, risk="low"
    ),
    ToolName.TODO_RESOLVE: ToolContract(
        required_fields_by_operation={ToolOperation.RESOLVE: ()}, read_only=True, risk="low"
    ),
    ToolName.TODO_MUTATION: ToolContract(
        required_fields_by_operation={
            ToolOperation.CREATE: ("title",),
            ToolOperation.UPDATE: ("itemId",),
            ToolOperation.DELETE: ("itemId",),
        },
        read_only=False,
        risk="high",
    ),
    ToolName.SCHEDULE_MUTATION: ToolContract(
        required_fields_by_operation={
            ToolOperation.PLACE: ("todoId", "date", "start", "duration"),
            ToolOperation.MOVE: ("todoId", "date", "start", "duration"),
            ToolOperation.RESIZE: ("todoId", "duration"),
            ToolOperation.REMOVE: ("todoId",),
        },
        read_only=False,
        risk="high",
    ),
}


def validate_tool_call(spec: ToolCallSpec) -> ValidationResult:
    """Validate a planned call without invoking a model or backend."""

    contract = TOOL_CONTRACTS.get(spec.tool)
    if contract is None:
        return ValidationResult(allowed=False, reason=f"unknown tool: {spec.tool.value}")
    required = contract.required_fields_by_operation.get(spec.operation)
    if required is None:
        return ValidationResult(
            allowed=False,
            reason=f"unsupported operation: {spec.tool.value}.{spec.operation.value}",
        )

    missing = [field for field in required if _missing(spec.args.get(field))]
    if spec.tool is ToolName.ACADEMIC_DETAIL and not (
        _present(spec.args.get("noticeId")) or _present(spec.args.get("externalId"))
    ):
        missing.append("noticeId or externalId")
    # A resolver without a clue intentionally returns the first candidate page.
    # This lets every update/delete request enter the same explicit selection
    # step instead of asking the user for an internal identifier first.
    if spec.tool is ToolName.TODO_MUTATION and spec.operation is ToolOperation.UPDATE:
        changed_fields = {
            key for key in spec.args if key in {
                "title", "subject", "dueDate", "endsAt", "allDay", "color", "important", "folderId", "completed"
            } and spec.args[key] is not None
        }
        pending_target = spec.args.get("itemId") == "__pending_todo_id__"
        if not changed_fields and not pending_target:
            missing.append("changes")

    if missing:
        return ValidationResult(
            allowed=False,
            missing_fields=list(dict.fromkeys(missing)),
            reason="required fields are missing",
        )
    return ValidationResult(allowed=True)


def _present(value: Any) -> bool:
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def _missing(value: Any) -> bool:
    return not _present(value)
