"""쓰기 operation별 저장 상태 readback 검증."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import StrictBool, StrictStr

from .changes import (
    Operation,
    ScheduleClearOperation,
    ScheduleSetOperation,
    TodoCreateOperation,
    TodoDeleteOperation,
    TodoUpdateOperation,
)
from .models import StrictModel


class VerifiedItem(StrictModel):
    saved_ref: StrictStr
    title: StrictStr
    scheduled_date: StrictStr | None = None
    planned_start: StrictStr | None = None
    planned_end: StrictStr | None = None
    in_library: StrictBool = False
    completed: StrictBool = False
    course_name: StrictStr | None = None


class OperationOutcome(StrictModel):
    operation_id: StrictStr
    status: Literal["success", "failed", "unknown", "skipped"]
    saved_ref: StrictStr | None = None
    error_code: StrictStr | None = None
    item: VerifiedItem | None = None


async def verify_operation(
    operation: Operation,
    saved_ref: str,
    client: Any,
) -> OperationOutcome:
    """승인한 필드가 실제 저장 상태와 일치하는지 확인한다."""

    try:
        raw = await client.get_todo(saved_ref)
    except Exception:
        return OperationOutcome(
            operation_id=operation.id,
            status="unknown",
            saved_ref=saved_ref,
            error_code="READBACK_FAILED",
        )

    if isinstance(operation, TodoDeleteOperation):
        return OperationOutcome(
            operation_id=operation.id,
            status="success" if raw is None else "failed",
            saved_ref=saved_ref,
            error_code=None if raw is None else "READBACK_MISMATCH",
        )
    if not isinstance(raw, dict):
        return OperationOutcome(
            operation_id=operation.id,
            status="unknown",
            saved_ref=saved_ref,
            error_code="READBACK_MISSING",
        )

    matches = _matches(operation, raw)
    return OperationOutcome(
        operation_id=operation.id,
        status="success" if matches else "failed",
        saved_ref=saved_ref,
        error_code=None if matches else "READBACK_MISMATCH",
        item=_verified_item(saved_ref, raw),
    )


def _matches(operation: Operation, raw: dict[str, Any]) -> bool:
    if isinstance(operation, TodoCreateOperation):
        return str(raw.get("title") or "") == operation.title
    if isinstance(operation, TodoUpdateOperation):
        checks = {
            "title": (operation.title, raw.get("title")),
            "subject": (operation.subject, raw.get("courseName")),
            "date": (operation.date, raw.get("scheduledDate") or raw.get("originalStartsAt")),
            "completed": (operation.completed, raw.get("completed")),
        }
        return all(expected is None or expected == actual for expected, actual in checks.values())
    if isinstance(operation, ScheduleSetOperation):
        return (
            _same_instant(raw.get("plannedStartAt"), operation.start)
            and _same_instant(raw.get("plannedEndAt"), operation.end)
        )
    if isinstance(operation, ScheduleClearOperation):
        times_cleared = raw.get("plannedStartAt") is None and raw.get("plannedEndAt") is None
        if operation.mode == "time_only":
            return times_cleared and not bool(raw.get("inLibrary", False))
        return times_cleared and bool(raw.get("inLibrary", False)) and raw.get("scheduledDate") is None
    return False


def _same_instant(left: Any, right: str) -> bool:
    try:
        left_dt = datetime.fromisoformat(str(left).replace("Z", "+00:00"))
        right_dt = datetime.fromisoformat(right.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if left_dt.tzinfo is None or right_dt.tzinfo is None:
        return str(left) == right
    return left_dt == right_dt


def _verified_item(saved_ref: str, raw: dict[str, Any]) -> VerifiedItem:
    return VerifiedItem(
        saved_ref=saved_ref,
        title=str(raw.get("title") or ""),
        scheduled_date=_string_or_none(raw.get("scheduledDate")),
        planned_start=_string_or_none(raw.get("plannedStartAt")),
        planned_end=_string_or_none(raw.get("plannedEndAt")),
        in_library=bool(raw.get("inLibrary", False)),
        completed=bool(raw.get("completed", False)),
        course_name=_string_or_none(raw.get("courseName")),
    )


def _string_or_none(value: Any) -> str | None:
    return None if value is None else str(value)


__all__ = ["OperationOutcome", "VerifiedItem", "verify_operation"]
