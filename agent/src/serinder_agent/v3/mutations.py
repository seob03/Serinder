"""Approved mutation calls and deterministic, independent storage verification."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta

from ..contracts import input_model_for
from ..date_range import SEOUL as _SEOUL
from ..models import PlannerRange
from .execution import ExecutionStep
from .facts import normalize_todo
from .journal import MutationJournal, payload_fingerprint


_TODO_OPERATIONS = {"create", "update", "delete"}
_SCHEDULE_OPERATIONS = {"place", "move", "resize", "remove"}
_SEMANTIC_FIELDS = (
    "id", "type", "title", "subject", "dueAt", "duePrecision", "deadlineKnown",
    "startsAt", "endsAt", "scheduledDate", "completed", "inLibrary", "allDay",
    "color", "important", "folderId", "displayOrder", "originalStartsAt",
)
_PRESERVED_FIELDS = ("title", "subject", "dueAt", "duePrecision", "allDay", "completed", "important", "color")
_OUTPUT_STATUS = {
    "create": "created", "update": "updated", "delete": "deleted",
    "place": "placed", "move": "moved", "resize": "resized", "remove": "removed",
}


def _operation(step: ExecutionStep) -> str:
    operation = step.operation.value
    if (step.tool.value == "todo_mutation" and operation in _TODO_OPERATIONS) or (
        step.tool.value == "schedule_mutation" and operation in _SCHEDULE_OPERATIONS
    ):
        return operation
    raise ValueError("unsupported mutation operation")


def _id(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not str(value).strip():
        raise ValueError("mutation requires an exact Todo ID")
    return str(value).strip()


def _items(raw: object) -> dict[str, dict]:
    if isinstance(raw, dict):
        raw = raw.get("items")
    if not isinstance(raw, list):
        raise ValueError("invalid Todo collection")
    items = {}
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("invalid Todo item")
        identifier = _id(item.get("id"))
        if identifier in items:
            raise ValueError("duplicate Todo ID")
        items[identifier] = item
    return items


def _normalize(item: dict, *, before: dict | None = None) -> dict:
    normalized = normalize_todo(item)
    if (
        before is not None and "dueAt" not in item and before.get("originalStartsAt") is not None
        and normalized.get("originalStartsAt") == before["originalStartsAt"]
    ):
        # Moving into/out of library must not manufacture or erase a known due
        # date. Reuse its provenance only after verifying the underlying value.
        for key in ("dueAt", "duePrecision", "deadlineKnown"):
            normalized[key] = before[key]
    # Raw transport fields (including headers) are not ledger metadata and must
    # not invalidate approval when the user's actual target remains unchanged.
    target = {key: normalized.get(key) for key in _SEMANTIC_FIELDS}
    target["id"] = _id(normalized.get("id"))
    target["subject"] = normalized.get("subject", normalized.get("courseName"))
    if "scheduledDate" not in item and normalized.get("startsAt"):
        target["scheduledDate"] = normalized["startsAt"][:10]
    if "plannedStartAt" in item or "plannedEndAt" in item:
        # CalendarItemResponse.endsAt belongs to the original Todo, whereas
        # normalize_todo.endsAt exposes plannedEndAt for schedule verification.
        target["todoEndsAt"] = normalize_todo({"endsAt": item.get("endsAt")})["endsAt"]
    return target


async def prepare_mutation(client, cookie: str, step: ExecutionStep) -> dict:
    """Bind the target and relevant planner state before asking for approval."""

    operation = _operation(step)
    identifier = None if operation == "create" else _id(
        step.args.get("todoId" if operation in _SCHEDULE_OPERATIONS else "itemId")
    )
    items = _items(await client.get_todo_candidates(cookie))
    if identifier is not None and identifier not in items:
        raise ValueError("mutation target does not exist")
    before = {
        "target": _normalize(items[identifier]) if identifier is not None else None,
        "ids": sorted(items),
    }
    if operation in _SCHEDULE_OPERATIONS:
        _, expected = _payload_and_expected(step, before)
        planner_range = _planner_range(before, expected)
        planner = await client.get_planner_items(cookie, planner_range, include_completed=True)
        before["planner"] = _planner_snapshot(planner, planner_range, identifier)
    return before


def _outcome(status: str, error: str | None = None, output: dict | None = None) -> dict:
    result = {"status": status, "output": output or {}}
    if error is not None:
        result["error"] = error
    return result


def _replay(record: dict) -> dict:
    if record["status"] == "reserved":
        return _outcome("unknown", "mutation_already_reserved")
    return record["result"] or _outcome(record["status"], "mutation_already_attempted")


def _payload_and_expected(step: ExecutionStep, before: dict) -> tuple[dict, dict]:
    operation = _operation(step)
    model = input_model_for(step.tool, step.operation)
    args = model.model_validate(step.args).model_dump(by_alias=True, exclude_unset=True)
    target = before["target"]
    expected = {key: target.get(key) for key in _PRESERVED_FIELDS} if target else {}
    if target and "todoEndsAt" in target and "endsAt" not in args:
        expected["todoEndsAt"] = target["todoEndsAt"]
    if operation in _TODO_OPERATIONS:
        payload = {key: value for key, value in args.items() if key != "itemId"}
        if operation == "update":
            for key in ("folderId", "inLibrary", "startsAt"):
                expected[key] = target.get(key)
            if "dueDate" not in payload:
                for key in ("originalStartsAt", "scheduledDate"):
                    expected[key] = target.get(key)
            if "endsAt" not in payload:
                expected["endsAt"] = target.get("endsAt")
        if operation == "create" and not payload["title"].strip():
            raise ValueError("empty title")
        for key, value in payload.items():
            if key == "dueDate":
                normalized = normalize_todo({"dueAt": value})
                expected.update(dueAt=normalized["dueAt"], duePrecision=normalized["duePrecision"])
            elif key == "endsAt":
                expected[key] = normalize_todo({"endsAt": value})["endsAt"]
            else:
                expected[key] = value.strip() if key == "title" and value is not None else value
        if operation == "create" and "dueDate" not in payload:
            expected.update(dueAt=None, duePrecision=None)
        return payload, expected

    payload = {"operation": operation, **{key: value for key, value in args.items() if key != "todoId"}}
    expected["originalStartsAt"] = target.get("originalStartsAt")
    for key in ("folderId", "displayOrder"):
        if key in args:
            expected[key] = args[key]
    if operation == "remove":
        expected.update(startsAt=None, endsAt=None, scheduledDate=None, folderId=None)
        return payload, expected
    if operation == "resize":
        if not target.get("startsAt") or args.get("duration") is None:
            raise ValueError("resize requires an existing start and duration")
        payload["start"] = target["startsAt"]
    if payload.get("start"):
        start = normalize_todo({"startsAt": payload["start"]})["startsAt"]
        start_dt = datetime.fromisoformat(start)
        day = start_dt.date().isoformat()
        if payload.get("date") is not None and payload["date"] != day:
            raise ValueError("date disagrees with start")
        duration = payload.get("duration") or 60
        expected.update(startsAt=start, endsAt=(start_dt + timedelta(minutes=duration)).isoformat(), scheduledDate=day)
    else:
        if operation != "move" or not payload.get("date"):
            raise ValueError("schedule requires start or move date")
        day = normalize_todo({"scheduledDate": payload["date"]})["scheduledDate"]
        expected["scheduledDate"] = day
        if target.get("startsAt"):
            old_start = datetime.fromisoformat(target["startsAt"])
            delta = datetime.fromisoformat(day).date() - old_start.date()
            expected["startsAt"] = (old_start + delta).isoformat()
            if target.get("endsAt"):
                expected["endsAt"] = (datetime.fromisoformat(target["endsAt"]) + delta).isoformat()
        else:
            expected.update(startsAt=None, endsAt=None)
    return payload, expected


def _planner_range(before: dict, expected: dict) -> PlannerRange:
    dates = [
        value[:10]
        for item in (before["target"] or {}, expected)
        for field in ("scheduledDate", "startsAt", "endsAt")
        if (value := item.get(field)) is not None
    ]
    # For an unscheduled removal, library is returned independently of this range.
    dates = dates or [datetime.now(_SEOUL).date().isoformat()]
    start = datetime.fromisoformat(min(dates)).replace(tzinfo=_SEOUL)
    end = datetime.fromisoformat(max(dates)).replace(tzinfo=_SEOUL) + timedelta(days=1)
    return PlannerRange(start=start, end=end)


def _planner_entry(item: dict) -> dict:
    kind = item.get("type") or "PERSONAL_TODO"
    if kind in {"IMPORTED_EVENT", "imported_event"}:
        # Imported-event DTOs often have null planned* fields: their actual
        # display interval still occupies time. Do not erase it as a Todo plan.
        value = {key: value for key, value in item.items() if key not in {"plannedStartAt", "plannedEndAt"}}
        value["startsAt"] = item.get("plannedStartAt") or item.get("startsAt")
        value["endsAt"] = item.get("plannedEndAt") or item.get("endsAt")
        kind = "IMPORTED_EVENT"
    elif kind in {"TODO", "PERSONAL_TODO"}:
        value, kind = item, "PERSONAL_TODO"
    else:
        raise ValueError("unsupported planner item type")
    normalized = _normalize(value)
    entry = {key: normalized[key] for key in (
        "id", "title", "startsAt", "endsAt", "scheduledDate", "allDay", "completed",
    )}
    return {"type": kind, **entry}


def _in_planner_range(item: dict, planner_range: PlannerRange) -> bool:
    if item["startsAt"] is not None:
        start = datetime.fromisoformat(item["startsAt"])
        if item["endsAt"] is not None:
            end = datetime.fromisoformat(item["endsAt"])
            if end < start:
                raise ValueError("invalid planner interval")
        else:
            end = start + timedelta(days=1) if item["allDay"] else start
    elif item["scheduledDate"] is not None:
        start = datetime.fromisoformat(item["scheduledDate"]).replace(tzinfo=_SEOUL)
        end = start + timedelta(days=1)
    else:
        raise ValueError("scheduled planner item has no date or interval")
    if start == end:
        return planner_range.start <= start < planner_range.end
    return start < planner_range.end and end > planner_range.start


def _planner_snapshot(planner: object, planner_range: PlannerRange, target_id: str) -> dict:
    if not isinstance(planner, dict) or any(not isinstance(planner.get(key), list) for key in ("scheduled", "library")):
        raise ValueError("invalid planner collection")
    snapshot = {"from": planner_range.start.isoformat(), "to": planner_range.end.isoformat()}
    for collection in ("scheduled", "library"):
        entries = {}
        for item in planner[collection]:
            if not isinstance(item, dict):
                raise ValueError("invalid planner item")
            if collection == "library" and (
                _id(item.get("id")) != target_id or item.get("type") not in {None, "TODO", "PERSONAL_TODO"}
            ):
                continue
            entry = _planner_entry(item)
            if collection == "scheduled" and not _in_planner_range(entry, planner_range):
                continue
            identity = (entry["type"], entry["id"])
            if identity in entries and entries[identity] != entry:
                raise ValueError("conflicting planner entries")
            entries[identity] = entry
        # Wire ordering, duplicate identical rows and raw response metadata do
        # not change the approved schedule. Existing overlaps are not rejected.
        snapshot[collection] = [entries[key] for key in sorted(entries)]
    return snapshot


async def _readback(client, cookie: str, step: ExecutionStep, before: dict, ids: set[str], response: object, expected: dict) -> dict:
    operation = step.operation.value
    if not isinstance(response, dict):
        return _outcome("unknown", "missing_mutation_response")
    try:
        identifier = _id(response.get("id"))
    except ValueError:
        return _outcome("unknown", "missing_response_id")
    if operation == "create":
        if identifier in ids:
            return _outcome("failed", "created_id_already_existed")
    elif identifier != before["target"]["id"]:
        return _outcome("failed", "mutation_response_id_mismatch")

    items = _items(await client.get_todo_candidates(cookie))
    if operation == "delete":
        if identifier in items:
            return _outcome("failed", "deleted_target_still_present")
        return _outcome("succeeded", output={
            "todo": before["target"], "status": "deleted", "deletedTodoId": identifier,
        })
    if identifier not in items:
        return _outcome("unknown", "readback_target_missing")
    evidence = before["target"] if operation in _SCHEDULE_OPERATIONS else None
    target = _normalize(items[identifier], before=evidence)
    if (
        operation in {"create", "update"} and step.args.get("dueDate") is not None
        and target.get("inLibrary") and "dueAt" not in items[identifier]
    ):
        # Generic library reads have no deadline provenance. An approved update
        # supplies that evidence only if the independently read original instant
        # AND its stored precision match; never infer it from the write response.
        requested = normalize_todo({"dueAt": step.args["dueDate"]})
        all_day = requested["duePrecision"] == "date"
        instant = datetime.fromisoformat(requested["dueAt"])
        if all_day:
            instant = instant.replace(tzinfo=_SEOUL)
        if target.get("allDay") is not all_day or target.get("originalStartsAt") != instant.isoformat():
            return _outcome("failed", "saved_fields_mismatch", {"todo": target})
        target.update({key: requested[key] for key in ("dueAt", "duePrecision", "deadlineKnown")})
    if not _matches(target, expected, operation):
        return _outcome("failed", "saved_fields_mismatch", {"todo": target})
    if operation in _SCHEDULE_OPERATIONS:
        planner = await client.get_planner_items(cookie, _planner_range(before, expected), include_completed=True)
        if not isinstance(planner, dict) or any(not isinstance(planner.get(key), list) for key in ("scheduled", "library")):
            raise ValueError("invalid planner collection")
        planner_items = _items([
            item for item in planner["scheduled"] + planner["library"]
            if isinstance(item, dict) and item.get("type") in {None, "TODO", "PERSONAL_TODO"}
        ])
        if identifier not in planner_items:
            return _outcome("unknown", "planner_target_missing")
        planned = _normalize(planner_items[identifier], before=evidence)
        if not _matches(planned, expected, operation):
            return _outcome("failed", "planner_fields_mismatch", {"todo": target})
    return _outcome("succeeded", output={"todo": target, "status": _OUTPUT_STATUS[operation]})


def _matches(target: dict, expected: dict, operation: str) -> bool:
    for key, value in expected.items():
        actual_key = key
        if (
            key == "endsAt" and operation in _TODO_OPERATIONS
            and "todoEndsAt" in target and "todoEndsAt" not in expected
        ):
            actual_key = "todoEndsAt"
        if target.get(actual_key) != value:
            return False
    return True


async def execute_mutation(
    client, cookie: str, step: ExecutionStep, *, before: dict, journal: MutationJournal,
    owner: str, thread_id: str, run_id: str, action_id: str, approval: dict,
) -> dict:
    """Check approval, revalidate, reserve, dispatch once, then verify storage.

    Callers bind approval to their authenticated owner/run. A journal reservation
    prevents retries even if a write or read-back loses its response. Backend
    exceptions are never included in the ledger because they may contain secrets.
    """

    step, before = step.model_copy(deep=True), deepcopy(before)
    binding = {"tool": step.tool.value, "operation": step.operation.value, "args": step.args, "before": before}
    fingerprint = payload_fingerprint(binding)
    if not isinstance(approval, dict) or approval.get("fingerprint") != fingerprint:
        return _outcome("stale", "approval_payload_mismatch")
    identity = (owner, thread_id, run_id, action_id)
    record = journal.get(*identity)
    if record is not None:
        if record["payload_fingerprint"] != fingerprint:
            return _outcome("stale", "journal_payload_mismatch")
        return _replay(record)
    try:
        current = await prepare_mutation(client, cookie, step)
    except ValueError:
        return _outcome("stale", "approval_target_missing_or_invalid")
    except Exception:
        return _outcome("unknown", "preflight_read_failed")
    if current["target"] != before.get("target"):
        return _outcome("stale", "approval_target_changed")
    if step.operation.value in _SCHEDULE_OPERATIONS and current["planner"] != before.get("planner"):
        return _outcome("stale", "approval_planner_changed")
    try:
        payload, expected = _payload_and_expected(step, before)
    except (ValueError, TypeError, KeyError):
        return _outcome("failed", "invalid_mutation_payload")
    try:
        reserved = journal.reserve(*identity, binding)
    except ValueError:
        return _outcome("stale", "journal_payload_mismatch")
    if not reserved:
        return _replay(journal.get(*identity))

    operation = step.operation.value
    try:
        if operation == "create":
            response = await client.create_todo(cookie, payload)
        elif operation == "update":
            response = await client.update_todo(cookie, before["target"]["id"], payload)
        elif operation == "delete":
            response = await client.delete_todo(cookie, before["target"]["id"])
        else:
            response = await client.mutate_schedule(cookie, before["target"]["id"], payload)
    except asyncio.CancelledError:
        result = _outcome("unknown", "mutation_cancelled_after_dispatch")
        journal.finish(*identity, "unknown", result=result)
        raise
    except Exception:
        result = _outcome("unknown", "mutation_dispatch_failed")
    else:
        try:
            result = await _readback(client, cookie, step, before, set(before["ids"]) | set(current["ids"]), response, expected)
        except asyncio.CancelledError:
            result = _outcome("unknown", "readback_cancelled")
            journal.finish(*identity, "unknown", result=result)
            raise
        except Exception:
            result = _outcome("unknown", "readback_failed")
    journal.finish(*identity, result["status"], result=result)
    return result
