"""승인된 ChangeSet을 dependency 순서로 한 번만 실행한다."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, StrictInt, StrictStr

from ..backend_client import BackendError
from .changes import (
    CandidateTarget,
    ChangeSet,
    Operation,
    OperationResultTarget,
    ScheduleClearOperation,
    ScheduleSetOperation,
    TodoCreateOperation,
    TodoDeleteOperation,
    TodoUpdateOperation,
    candidate_fingerprint,
    change_set_digest,
)
from .models import StrictModel
from .verification import OperationOutcome, VerifiedItem, verify_operation
from .workflows import Candidate


class OperationRecord(StrictModel):
    operation_id: StrictStr
    status: Literal["pending", "dispatched", "success", "failed", "unknown"] = "pending"
    attempts: StrictInt = Field(default=0, ge=0)
    saved_id: StrictStr | None = None
    error_code: StrictStr | None = None
    outcome: OperationOutcome | None = None


class MutationLedger:
    """Task 6에서 영속화할 operation 단위 실행 기록의 메모리 구현."""

    def __init__(self, *, candidates: list[Candidate] | None = None):
        self._records: dict[str, OperationRecord] = {}
        self._candidates = {
            candidate.selection_token: candidate
            for candidate in (candidates or [])
        }

    def operation(self, operation_id: str) -> OperationRecord:
        return self._records.setdefault(
            operation_id,
            OperationRecord(operation_id=operation_id),
        )

    def candidate(self, candidate_ref: str) -> Candidate | None:
        return self._candidates.get(candidate_ref)

    def register_candidate(self, candidate: Candidate) -> None:
        self._candidates[candidate.selection_token] = candidate

    def claim(self, operation_id: str) -> bool:
        return True

    def persist(self, record: OperationRecord) -> None:
        pass


class ExecutionResult(StrictModel):
    status: Literal[
        "success",
        "partial",
        "failed",
        "unknown",
        "reapproval_required",
    ]
    outcomes: list[OperationOutcome] = Field(default_factory=list)
    items: list[VerifiedItem] = Field(default_factory=list)
    error_code: StrictStr | None = None


async def execute_changes(
    change_set: ChangeSet,
    client: Any,
    ledger: MutationLedger,
) -> ExecutionResult:
    """이미 성공·실패·미확인인 operation은 자동으로 다시 보내지 않는다."""

    if change_set.status != "approved":
        return ExecutionResult(status="failed", error_code="APPROVAL_REQUIRED")
    if change_set.approval_digest != change_set_digest(change_set):
        return ExecutionResult(status="failed", error_code="APPROVAL_INVALID")

    terminal = _terminal_result(change_set, ledger)
    if terminal is not None:
        return terminal

    if not await _preconditions_hold(change_set, client, ledger):
        return ExecutionResult(
            status="reapproval_required",
            error_code="TARGET_CHANGED",
        )

    outcomes: list[OperationOutcome] = []
    for operation in change_set.operations:
        record = ledger.operation(operation.id)
        if record.status == "success" and record.outcome is not None:
            outcomes.append(record.outcome)
            continue
        if record.status in {"failed", "unknown"}:
            break

        if record.status == "dispatched":
            return ExecutionResult(status="unknown", error_code="DISPATCH_UNKNOWN")

        target_id = _target_id(operation, ledger)
        if not isinstance(operation, TodoCreateOperation) and target_id is None:
            outcome = OperationOutcome(
                operation_id=operation.id,
                status="skipped",
                error_code="DEPENDENCY_NOT_AVAILABLE",
            )
            outcomes.append(outcome)
            break

        if not ledger.claim(operation.id):
            return ExecutionResult(status="unknown", error_code="OPERATION_IN_PROGRESS")
        record.status = "dispatched"
        record.attempts += 1
        ledger.persist(record)
        try:
            response = await _dispatch(operation, target_id, client)
        except BackendError as exc:
            uncertain = exc.code in {"BACKEND_TIMEOUT", "BACKEND_UNAVAILABLE"}
            record.status = "unknown" if uncertain else "failed"
            record.error_code = exc.code
            record.outcome = OperationOutcome(
                operation_id=operation.id,
                status="unknown" if uncertain else "failed",
                saved_ref=record.saved_id,
                error_code=exc.code,
            )
            ledger.persist(record)
            outcomes.append(record.outcome)
            break
        except TimeoutError:
            record.status = "unknown"
            record.error_code = "DISPATCH_UNKNOWN"
            record.outcome = OperationOutcome(
                operation_id=operation.id,
                status="unknown",
                error_code="DISPATCH_UNKNOWN",
            )
            ledger.persist(record)
            outcomes.append(record.outcome)
            break

        saved_id = _saved_id(operation, target_id, response)
        if saved_id is None:
            record.status = "unknown"
            record.error_code = "SAVED_ID_UNKNOWN"
            record.outcome = OperationOutcome(
                operation_id=operation.id,
                status="unknown",
                error_code="SAVED_ID_UNKNOWN",
            )
            ledger.persist(record)
            outcomes.append(record.outcome)
            break
        record.saved_id = saved_id

        outcome = await verify_operation(operation, saved_id, client)
        record.outcome = outcome
        if outcome.status == "success":
            record.status = "success"
        elif outcome.status == "failed":
            # 쓰기는 반환됐지만 기대 상태와 다르므로 같은 operation을 재전송하지 않는다.
            record.status = "unknown"
            record.error_code = outcome.error_code
        else:
            record.status = "unknown"
            record.error_code = outcome.error_code
        ledger.persist(record)
        outcomes.append(outcome)
        if record.status != "success":
            break

    return _result_from_records(change_set, ledger, extra_outcomes=outcomes)


async def _preconditions_hold(
    change_set: ChangeSet,
    client: Any,
    ledger: MutationLedger,
) -> bool:
    for precondition in change_set.preconditions:
        candidate = ledger.candidate(precondition.candidate_ref)
        if candidate is None:
            return False
        try:
            raw = await client.get_todo(candidate.backend_id)
        except Exception:
            return False
        if not isinstance(raw, dict):
            return False
        current = Candidate(
            selection_token=candidate.selection_token,
            backend_id=candidate.backend_id,
            title=str(raw.get("title") or ""),
            date=_string_or_none(raw.get("scheduledDate") or raw.get("originalStartsAt")),
            course_name=_string_or_none(raw.get("courseName")),
            planned_start=_string_or_none(raw.get("plannedStartAt")),
            planned_end=_string_or_none(raw.get("plannedEndAt")),
            completed=bool(raw.get("completed", False)),
        )
        if candidate_fingerprint(current) != precondition.fingerprint:
            return False
    return True


async def _dispatch(operation: Operation, target_id: str | None, client: Any) -> Any:
    if isinstance(operation, TodoCreateOperation):
        payload: dict[str, Any] = {"title": operation.title}
        if operation.subject is not None:
            payload["subject"] = operation.subject
        if operation.original_date is not None:
            payload["originalDate"] = operation.original_date
            payload["dueDate"] = operation.original_date
        if operation.deadline is not None:
            payload["deadline"] = operation.deadline.value
        return await client.create_todo(payload)
    if isinstance(operation, TodoUpdateOperation):
        payload = {
            key: value for key, value in {
                "title": operation.title,
                "subject": operation.subject,
                "date": operation.date,
                "completed": operation.completed,
            }.items() if value is not None
        }
        return await client.update_todo(target_id, payload)
    if isinstance(operation, TodoDeleteOperation):
        return await client.delete_todo(target_id)
    if isinstance(operation, ScheduleSetOperation):
        start = datetime.fromisoformat(operation.start.replace("Z", "+00:00"))
        end = datetime.fromisoformat(operation.end.replace("Z", "+00:00"))
        duration = int((end - start).total_seconds() // 60)
        return await client.mutate_schedule(target_id, {
            "operation": "set_time",
            "start": operation.start,
            "end": operation.end,
            "duration": duration,
        })
    if isinstance(operation, ScheduleClearOperation):
        return await client.mutate_schedule(target_id, {
            "operation": "clear_time" if operation.mode == "time_only" else "move_to_library",
        })
    raise RuntimeError("unsupported operation")


def _target_id(operation: Operation, ledger: MutationLedger) -> str | None:
    target = getattr(operation, "target", None)
    if isinstance(target, CandidateTarget):
        candidate = ledger.candidate(target.candidate_ref)
        return candidate.backend_id if candidate else None
    if isinstance(target, OperationResultTarget):
        return ledger.operation(target.operation_result).saved_id
    return None


def _saved_id(operation: Operation, target_id: str | None, response: Any) -> str | None:
    if isinstance(operation, TodoCreateOperation):
        if not isinstance(response, dict) or not response.get("id"):
            return None
        return str(response["id"])
    return target_id


def _terminal_result(change_set: ChangeSet, ledger: MutationLedger) -> ExecutionResult | None:
    records = [ledger.operation(operation.id) for operation in change_set.operations]
    if any(record.status == "dispatched" for record in records):
        return ExecutionResult(status="unknown", error_code="DISPATCH_UNKNOWN")
    if all(record.status == "pending" for record in records):
        return None
    if any(record.status in {"dispatched", "pending"} for record in records) and not any(
        record.status in {"failed", "unknown"} for record in records
    ):
        return None
    return _result_from_records(change_set, ledger)


def _result_from_records(
    change_set: ChangeSet,
    ledger: MutationLedger,
    *,
    extra_outcomes: list[OperationOutcome] | None = None,
) -> ExecutionResult:
    records = [ledger.operation(operation.id) for operation in change_set.operations]
    outcomes = [record.outcome for record in records if record.outcome is not None]
    if not outcomes and extra_outcomes:
        outcomes = extra_outcomes
    statuses = [record.status for record in records]
    successes = sum(status == "success" for status in statuses)
    if "unknown" in statuses:
        status = "unknown" if successes == 0 else "partial"
    elif "failed" in statuses:
        status = "failed" if successes == 0 else "partial"
    elif successes == len(records):
        status = "success"
    elif successes:
        status = "partial"
    else:
        status = "failed"

    by_saved_ref: dict[str, VerifiedItem] = {}
    for outcome in outcomes:
        if outcome.item is not None:
            by_saved_ref[outcome.item.saved_ref] = outcome.item
    return ExecutionResult(
        status=status,
        outcomes=outcomes,
        items=list(by_saved_ref.values()),
    )


def _string_or_none(value: Any) -> str | None:
    return None if value is None else str(value)


__all__ = [
    "ExecutionResult",
    "MutationLedger",
    "OperationRecord",
    "execute_changes",
]
