"""쓰기 operation별 저장 상태 readback 검증."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, StrictBool, StrictStr

from .changes import (
    Operation,
    ScheduleClearOperation,
    SchedulePlaceOperation,
    ScheduleSetOperation,
    TodoCreateOperation,
    TodoDeleteOperation,
    TodoUpdateOperation,
)
from .models import StrictModel


class VerifiedItem(StrictModel):
    saved_ref: StrictStr
    title: StrictStr
    due_date: StrictStr | None = None
    placement_date: StrictStr | None = None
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
    verified_fields: list[StrictStr] = Field(default_factory=list)
    mismatched_fields: list[StrictStr] = Field(default_factory=list)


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
        deleted = raw is None
        return OperationOutcome(
            operation_id=operation.id,
            status="success" if deleted else "failed",
            saved_ref=saved_ref,
            error_code=None if deleted else "READBACK_MISMATCH",
            verified_fields=["deleted"] if deleted else [],
            mismatched_fields=[] if deleted else ["deleted"],
        )
    if not isinstance(raw, dict):
        return OperationOutcome(
            operation_id=operation.id,
            status="unknown",
            saved_ref=saved_ref,
            error_code="READBACK_MISSING",
        )

    verified_fields, mismatched_fields = _field_results(operation, raw)
    matches = not mismatched_fields
    return OperationOutcome(
        operation_id=operation.id,
        status="success" if matches else "failed",
        saved_ref=saved_ref,
        error_code=None if matches else "READBACK_MISMATCH",
        item=_verified_item(saved_ref, raw),
        verified_fields=verified_fields,
        mismatched_fields=mismatched_fields,
    )


def _field_results(
    operation: Operation,
    raw: dict[str, Any],
) -> tuple[list[str], list[str]]:
    checks: dict[str, bool] = {}
    if isinstance(operation, TodoCreateOperation):
        checks["title"] = str(raw.get("title") or "") == operation.title
    elif isinstance(operation, TodoUpdateOperation):
        if operation.title is not None:
            checks["title"] = operation.title == raw.get("title")
        if operation.subject is not None:
            checks["subject"] = operation.subject == (raw.get("courseName") or raw.get("subject"))
        if operation.due_date is not None:
            checks["due_date"] = _same_local_date(
                raw.get("originalStartsAt") or raw.get("dueAt"),
                operation.due_date,
            )
        if operation.completed is not None:
            checks["completed"] = operation.completed == raw.get("completed")
    elif isinstance(operation, SchedulePlaceOperation):
        checks["placement_date"] = _same_local_date(
            raw.get("scheduledDate"),
            operation.date,
        )
    elif isinstance(operation, ScheduleSetOperation):
        checks["planned_start"] = _same_instant(raw.get("plannedStartAt"), operation.start)
        checks["planned_end"] = _same_instant(raw.get("plannedEndAt"), operation.end)
    elif isinstance(operation, ScheduleClearOperation):
        times_cleared = raw.get("plannedStartAt") is None and raw.get("plannedEndAt") is None
        if operation.mode == "time_only":
            checks["planned_time"] = times_cleared
            checks["placement"] = not bool(raw.get("inLibrary", False))
        else:
            checks["planned_time"] = times_cleared
            checks["placement"] = (
                bool(raw.get("inLibrary", False))
                and raw.get("scheduledDate") is None
            )
    verified = [name for name, matches in checks.items() if matches]
    mismatched = [name for name, matches in checks.items() if not matches]
    return verified, mismatched


def _same_instant(left: Any, right: str) -> bool:
    try:
        left_dt = datetime.fromisoformat(str(left).replace("Z", "+00:00"))
        right_dt = datetime.fromisoformat(right.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if left_dt.tzinfo is None or right_dt.tzinfo is None:
        return str(left) == right
    return left_dt == right_dt


def _same_local_date(left: Any, right: Any, timezone_name: str = "Asia/Seoul") -> bool:
    return _to_local_date(left, timezone_name) == _to_local_date(right, timezone_name)


def _to_local_date(value: Any, timezone_name: str = "Asia/Seoul") -> date | None:
    if value is None:
        return None
    text = str(value)
    try:
        if len(text) == 10:
            return date.fromisoformat(text)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(ZoneInfo(timezone_name))
        return parsed.date()
    except (ValueError, ZoneInfoNotFoundError):
        return None


def _verified_item(saved_ref: str, raw: dict[str, Any]) -> VerifiedItem:
    return VerifiedItem(
        saved_ref=saved_ref,
        title=str(raw.get("title") or ""),
        due_date=(
            value.isoformat()
            if (value := _to_local_date(raw.get("originalStartsAt") or raw.get("dueAt")))
            else None
        ),
        placement_date=(
            value.isoformat()
            if (value := _to_local_date(raw.get("scheduledDate")))
            else None
        ),
        planned_start=_string_or_none(raw.get("plannedStartAt")),
        planned_end=_string_or_none(raw.get("plannedEndAt")),
        in_library=bool(raw.get("inLibrary", False)),
        completed=bool(raw.get("completed", False)),
        course_name=_string_or_none(raw.get("courseName")),
    )


def _string_or_none(value: Any) -> str | None:
    return None if value is None else str(value)


__all__ = ["OperationOutcome", "VerifiedItem", "verify_operation"]
