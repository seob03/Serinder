"""Deterministic v3 facts; no model, network, or graph-state dependencies.

Dates keep day precision. Datetimes must include a timezone and are normalized
to Asia/Seoul, matching date_resolution's calendar convention. Unknown facts
remain None; invalid facts raise ValueError rather than looking like no results.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, time, timezone
import hashlib
import json
import math
import re
from typing import Any
from ..date_range import SEOUL as _SEOUL
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATETIME = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?"
    r"(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)"
)
_TIME_FIELDS = ("startsAt", "endsAt", "originalStartsAt", "plannedStartAt", "plannedEndAt")


def _temporal(value: Any, *, day_allowed: bool = False) -> date | datetime:
    if not isinstance(value, str):
        raise ValueError("date/time must be an ISO string")
    try:
        if day_allowed and _DATE.fullmatch(value):
            return date.fromisoformat(value)
        if _DATETIME.fullmatch(value):
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(_SEOUL)
    except (ValueError, OverflowError) as exc:
        raise ValueError("invalid calendar date/time") from exc
    raise ValueError("expected YYYY-MM-DD or an ISO datetime with timezone")


def _day(value: Any) -> date:
    result = _temporal(value, day_allowed=True)
    if isinstance(result, datetime):
        raise ValueError("expected a date without time")
    return result


def _normalize_times(item: dict) -> dict:
    result = deepcopy(item)
    for name in _TIME_FIELDS:
        if item.get(name) is not None:
            result[name] = _temporal(item[name]).isoformat()
    if item.get("scheduledDate") is not None:
        result["scheduledDate"] = _day(item["scheduledDate"]).isoformat()
    return result


_FIELDS = {
    "todo": frozenset({
        "id", "type", "title", "dueAt", "duePrecision", "deadlineKnown",
        "startsAt", "endsAt", "scheduledDate", "completed", "inLibrary",
        "plannedStartAt", "plannedEndAt", "originalStartsAt", "allDay",
        "courseId", "courseName", "folderId", "folderName", "important",
    }),
    "notice": frozenset({"id", "title", "content", "body", "text", "summary", "courseName", "sourceUrl", "publishedAt"}),
    "planner": frozenset({"scheduled", "library", "items", "from", "to", "fromDate", "toDate"}),
    "slot": frozenset({"start", "end", "date", "durationMinutes"}),
    "slots": frozenset({"freeSlots", "slots", "from", "to"}),
    "deadlines": frozenset({"deadlines", "count", "from", "to"}),
    "scalar": frozenset({"value"}),
    "read_result": frozenset({
        "tool", "candidates", "notice", "notices", "course", "plannerData",
        "scheduled", "unplaced_todos", "deadlines", "conflicts", "free_slots",
        "lastSyncedAt", "noticeCount", "from", "to",
    }),
}


def _scalar(value: Any) -> Any:
    if value is not None and not isinstance(value, (str, bool, int, float)):
        raise ValueError("scalar must be a JSON primitive")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("scalar must be finite")
    if isinstance(value, str) and re.match(r"^\d{4}(?:-|\d{4}$)", value):
        return _temporal(value, day_allowed=True).isoformat()
    return value


def _slot(value: Any) -> dict:
    if not isinstance(value, dict):
        raise ValueError("slot must be an object")
    start, end = _temporal(value.get("start")), _temporal(value.get("end"))
    if end <= start:
        raise ValueError("slot end must be after start")
    result = deepcopy(value)
    result.update(start=start.isoformat(), end=end.isoformat())
    if value.get("date") is not None:
        result["date"] = _day(value["date"]).isoformat()
        if result["date"] != start.date().isoformat():
            raise ValueError("slot date must match its start in Seoul")
    return result


def _normalize_value(kind: str, value: Any) -> Any:
    if kind not in _FIELDS:
        raise ValueError("unsupported fact kind")
    if kind == "scalar":
        return _scalar(value)
    if kind == "todo":
        return normalize_todo(value)
    if kind == "slot":
        return _slot(value)
    if kind in {"slots", "deadlines"}:
        if isinstance(value, list):
            normalize = _slot if kind == "slots" else normalize_todo
            return [normalize(item) for item in value]
        if not isinstance(value, dict):
            raise ValueError(f"{kind} must be a collection or result object")
        keys = ("freeSlots", "slots") if kind == "slots" else ("deadlines",)
        if not any(key in value for key in keys):
            raise ValueError(f"{kind} result has no collection")
        result = deepcopy(value)
        for key in keys:
            if key in value:
                if not isinstance(value[key], list):
                    raise ValueError(f"{key} must be a list")
                result[key] = _normalize_value(kind, value[key])
    else:
        if not isinstance(value, dict):
            raise ValueError(f"{kind} must be an object")
        result = deepcopy(value)
    if kind == "planner":
        for key in ("scheduled", "library", "items"):
            if key in result and (
                not isinstance(result[key], list) or any(not isinstance(item, dict) for item in result[key])
            ):
                raise ValueError(f"{key} must contain objects")
            if key in result:
                result[key] = [_normalize_times(item) for item in result[key]]
    if kind in {"planner", "slots", "deadlines"}:
        for key in ("from", "to", "fromDate", "toDate"):
            if result.get(key) is not None:
                result[key] = _temporal(result[key], day_allowed=True).isoformat()
    return result


def _semantic(value: Any) -> Any:
    # Raw wire spelling is retained for provenance, not semantic versioning.
    if isinstance(value, dict):
        return {key: _semantic(item) for key, item in value.items() if key != "raw"}
    if isinstance(value, list):
        return [_semantic(item) for item in value]
    return value


class FactStore:
    """Run-local references backed by JSON-serializable, detached snapshots.

    snapshot() maps ref IDs to kind/value/source/confirmed and provenance. Pass
    that mapping to entries to restore. Same meaning retains its reference and
    version; a changed object from the same source adds a version, retaining the
    old entry and listing it in supersedes. Confirmation is monotonic per value.
    """

    def __init__(self, run_id: str, entries: dict | None = None):
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("run_id is required")
        self.run_id = run_id
        self._entries: dict[str, dict] = {}
        if entries is not None:
            if not isinstance(entries, dict):
                raise ValueError("entries must be a ref-keyed mapping")
            for ref, entry in entries.items():
                if not isinstance(entry, dict) or entry.get("run_id") != run_id:
                    raise ValueError("fact belongs to a different run")
                try:
                    value = _normalize_value(entry["kind"], entry["value"])
                    self._validate_source(entry["source"], entry["confirmed"])
                    if ref != self._reference(entry["kind"], value, entry["source"]):
                        raise ValueError("reference does not match fact")
                    for name in ("created_at", "observed_at"):
                        _temporal(entry[name])
                    if type(entry["version"]) is not int or entry["version"] < 1:
                        raise ValueError("invalid fact version")
                except (KeyError, TypeError) as exc:
                    raise ValueError("invalid fact snapshot") from exc
                self._entries[ref] = deepcopy(entry) | {"value": value}

    @staticmethod
    def _validate_source(source: str, confirmed: bool) -> None:
        if not isinstance(source, str) or not source.strip():
            raise ValueError("source is required")
        if type(confirmed) is not bool:
            raise ValueError("confirmed must be boolean")

    def _reference(self, kind: str, value: Any, source: str) -> str:
        try:
            # Raw provenance must also survive the snapshot's JSON round trip.
            json.dumps(value, allow_nan=False)
            payload = json.dumps(
                [self.run_id, kind, source, _semantic(value)],
                sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("fact must be JSON serializable") from exc
        return "fact:" + hashlib.sha256(payload.encode()).hexdigest()

    def add(self, kind: str, value: Any, source: str, *, confirmed: bool = False) -> str:
        self._validate_source(source, confirmed)
        normalized = _normalize_value(kind, value)
        ref = self._reference(kind, normalized, source)
        observed = datetime.now(timezone.utc).isoformat()
        if ref in self._entries:
            entry = self._entries[ref]
            entry["observed_at"] = observed
            entry["confirmed"] = entry["confirmed"] or confirmed
            return ref

        identity = self._object_identity(kind, normalized)
        predecessors = [key for key, entry in self._entries.items()
                        if entry["kind"] == kind and entry["source"] == source
                        and identity is not None
                        and self._object_identity(kind, entry["value"]) == identity]
        version = 1 + max((self._entries[key]["version"] for key in predecessors), default=0)
        self._entries[ref] = {
            "run_id": self.run_id, "kind": kind, "value": normalized, "source": source,
            "confirmed": confirmed, "created_at": observed, "observed_at": observed,
            "version": version, "supersedes": predecessors,
        }
        return ref

    @staticmethod
    def _object_identity(kind: str, value: Any) -> tuple | None:
        if kind == "scalar":
            return ("scalar",)
        if not isinstance(value, dict):
            return None
        identity = (value.get("type"), value.get("id"))
        return identity if any(part is not None for part in identity) else None

    def resolve(self, ref_id: str, *, kind: str | None = None, field: str | None = None) -> Any:
        if not isinstance(ref_id, str) or ref_id not in self._entries:
            raise ValueError("unknown reference for this run")
        entry = self._entries[ref_id]
        if kind is not None and entry["kind"] != kind:
            raise ValueError(f"reference kind mismatch: expected {kind}, got {entry['kind']}")
        value = entry["value"]
        if field is not None:
            if not isinstance(field, str) or field not in _FIELDS[entry["kind"]]:
                raise ValueError("field is not allowlisted")
            if entry["kind"] != "scalar":
                if not isinstance(value, dict) or field not in value:
                    raise ValueError("field is absent from referenced object")
                value = value[field]
        return deepcopy(value)

    def snapshot(self) -> dict:
        return deepcopy(self._entries)


def _bound(value: str, *, end: bool = False) -> datetime:
    parsed = _temporal(value, day_allowed=True)
    if isinstance(parsed, datetime):
        return parsed
    return datetime.combine(parsed, time.max if end else time.min, tzinfo=_SEOUL)


def deadline_summary(items, from_date=None, to_date=None) -> list[dict]:
    """Return known Todo deadlines in due order, with stable input-order ties.

    Date bounds are inclusive Seoul days. Day-precision deadlines intersect a
    datetime range if any part of that day is in range; no time is invented in
    the returned facts. Imported events are not Todo deadlines.
    """
    lower = _bound(from_date) if from_date is not None else None
    upper = _bound(to_date, end=True) if to_date is not None else None
    if lower is not None and upper is not None and lower > upper:
        raise ValueError("deadline range is reversed")
    if not isinstance(items, list):
        raise ValueError("items must be a list")
    known = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("todo must be an object")
        if item.get("type") == "IMPORTED_EVENT":
            continue
        normalized = normalize_todo(item)
        due = normalized["dueAt"]
        if due is None:
            continue
        if lower is not None and _bound(due, end=True) < lower:
            continue
        if upper is not None and _bound(due) > upper:
            continue
        known.append(normalized)
    return sorted(known, key=lambda item: _bound(item["dueAt"]))


def select_slot(slots, order="earliest", duration=None) -> dict:
    """Select by start instant; duration is positive minutes, not slot metadata.

    Ties retain input order for both directions. Return an unmodified detached
    chosen slot; callers may register it with kind='slot' for named references.
    """
    if order not in {"earliest", "latest"}:
        raise ValueError("unsupported slot order")
    if duration is not None and (
        isinstance(duration, bool) or not isinstance(duration, (int, float))
        or not math.isfinite(duration) or duration <= 0
    ):
        raise ValueError("duration must be positive minutes")
    if not isinstance(slots, list):
        raise ValueError("slots must be a list")
    candidates = []
    for value in slots:
        slot = _slot(value)
        start, end = _temporal(slot["start"]), _temporal(slot["end"])
        if duration is None or (end - start).total_seconds() / 60 >= duration:
            candidates.append((start, value))
    if not candidates:
        raise ValueError("no slot satisfies the constraints")
    choose = min if order == "earliest" else max
    return deepcopy(choose(candidates, key=lambda candidate: candidate[0])[1])


_QUOTE_DATES = re.compile(
    r"(?<!\d)(?:(\d{4})-(\d{2})-(\d{2})|"
    r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일)(?!\d)"
)
_QUOTE_MONTH_DAYS = re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일(?!\d)")
_QUOTE_KOREAN_DATETIMES = re.compile(
    r"(?<!\d)(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일\s*"
    r"(?:(오전|오후)\s*)?(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?(?!\d)"
)
_LOCAL_DATETIME_MINUTE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")


def _evidence_source_ref(entries: dict[str, dict], source_ref: str) -> str:
    if source_ref in entries:
        return source_ref
    if not isinstance(source_ref, str) or len(source_ref) < len("fact:") + 60:
        raise ValueError("unknown reference for this run")
    candidates = [
        ref for ref in entries
        if ref.startswith(source_ref) and len(ref) - len(source_ref) <= 2
    ]
    if len(candidates) != 1:
        raise ValueError("unknown reference for this run")
    return candidates[0]


def _evidence_scalar(value: Any) -> Any:
    if isinstance(value, str) and _LOCAL_DATETIME_MINUTE.fullmatch(value):
        return _temporal(value.replace(" ", "T") + ":00+09:00").isoformat()
    return _scalar(value)


def accept_fact(
    store: FactStore, source_ref: str, value: Any, quote: str, *, now: datetime | str | None = None,
) -> str:
    """Accept an evidence-backed scalar; this never grants user confirmation.

    A quote must occur in a notice text field, not metadata. Dates require a
    single matching explicit ISO/Korean calendar date. A yearless Korean date
    uses only an explicitly supplied timezone-aware run time, recorded as
    evidence; it never reads the machine clock. Datetimes additionally
    require the matching ISO instant; a date quote cannot supply a made-up time.
    Ambiguous or unsupported expressions raise ValueError for caller clarification.
    """
    if not isinstance(quote, str) or not quote.strip():
        raise ValueError("quote is required")
    entries = store.snapshot()
    source_ref = _evidence_source_ref(entries, source_ref)
    entry = entries[source_ref]
    if entry["kind"] == "read_result":
        candidates = [
            ref for ref, candidate in entries.items()
            if candidate["kind"] == "notice" and candidate["source"] == entry["source"]
            and any(
                isinstance(candidate["value"].get(key), str) and quote in candidate["value"][key]
                for key in ("title", "content", "body", "text", "summary")
            )
        ]
        if len(candidates) != 1:
            raise ValueError("read result must resolve to one quoted notice")
        source_ref = candidates[0]
    source = store.resolve(source_ref, kind="notice")
    if not any(
        isinstance(source.get(key), str) and quote in source[key]
        for key in ("title", "content", "body", "text", "summary")
    ):
        raise ValueError("quote is not present in the source text")
    normalized = _evidence_scalar(value)
    context = {}
    if isinstance(normalized, str) and (_DATE.fullmatch(normalized) or _DATETIME.fullmatch(normalized)):
        target = _temporal(normalized, day_allowed=True)
        # Datetime fragments are consumed first so UTC dates at the Seoul
        # boundary are compared as instants, not as their raw date prefixes.
        instants = [_temporal(match.group()) for match in _DATETIME.finditer(quote)]
        without_times = _DATETIME.sub("", quote)
        korean_matches = list(_QUOTE_KOREAN_DATETIMES.finditer(without_times))
        for match in korean_matches:
            year, month, day, meridiem, hour, minute = match.groups()
            hour = int(hour)
            if meridiem:
                if not 1 <= hour <= 12:
                    raise ValueError("quote contains an invalid Korean clock time")
                hour = hour % 12 + (12 if meridiem == "오후" else 0)
            try:
                instants.append(datetime(
                    int(year), int(month), int(day), hour, int(minute or 0), tzinfo=_SEOUL,
                ))
            except ValueError as exc:
                raise ValueError("quote contains an invalid calendar date/time") from exc
        without_times = _QUOTE_KOREAN_DATETIMES.sub("", without_times)
        days = set()
        for match in _QUOTE_DATES.finditer(without_times):
            parts = match.groups()[:3] if match.group(1) else match.groups()[3:]
            try:
                days.add(date(*(int(part) for part in parts)))
            except ValueError as exc:
                raise ValueError("quote contains an invalid calendar date") from exc
        yearless = list(_QUOTE_MONTH_DAYS.finditer(_QUOTE_DATES.sub("", without_times)))
        if yearless:
            if now is None:
                raise ValueError("yearless date requires explicit run now evidence")
            current = _temporal(now.isoformat() if isinstance(now, datetime) else now)
            # A shortened quote cannot erase an explicit source year. Reject
            # such extraction so the caller can quote the full dated text.
            for key in ("title", "content", "body", "text", "summary"):
                text = source.get(key)
                if isinstance(text, str):
                    for occurrence in re.finditer(re.escape(quote), text):
                        if re.search(r"\d{4}\s*년\s*$", text[:occurrence.start()]):
                            raise ValueError("quote omits the source's explicit year")
            try:
                days.update(date(current.year, int(match[1]), int(match[2])) for match in yearless)
            except ValueError as exc:
                raise ValueError("quote contains an invalid calendar date") from exc
            context = {"now": current.isoformat(), "inferred_year": current.year}
        if isinstance(target, datetime):
            if days or not instants or set(instants) != {target}:
                raise ValueError("quote does not establish this precise instant")
        elif days | {instant.date() for instant in instants} != {target}:
            raise ValueError("quote contains a different or ambiguous date")
    ref = store.add("scalar", normalized, source_ref)
    evidence = store._entries[ref].setdefault("evidence", [])
    item = {"source_ref": source_ref, "quote": quote, **context}
    if item not in evidence:
        evidence.append(item)
    return ref


def normalize_todo(item: dict) -> dict:
    """Normalize a fixture or CalendarItemResponse, retaining a detached raw copy.

    A DTO's originalStartsAt is the Todo due date; its startsAt is merely the
    display placement. Presence of planned* fields (even null) takes precedence
    for the scheduled interval. Library DTO dates have unknown provenance unless
    an explicit dueAt is supplied by the caller's evidence/user-input adapter.
    """
    if not isinstance(item, dict):
        raise ValueError("todo must be an object")
    for name in ("completed", "inLibrary", "allDay", "deadlineKnown"):
        if item.get(name) is not None and type(item[name]) is not bool:
            raise ValueError(f"{name} must be boolean or null")
    precision = item.get("duePrecision")
    if precision not in (None, "date", "datetime"):
        raise ValueError("invalid due precision")
    result = _normalize_times(item)

    explicit = "dueAt" in item
    due = _temporal(item["dueAt"], day_allowed=True) if item.get("dueAt") is not None else None
    if not explicit and not item.get("inLibrary") and item.get("originalStartsAt") is not None:
        due = _temporal(item["originalStartsAt"])
        if item.get("allDay"):
            due = due.date()
    if item.get("deadlineKnown") is False:
        due = None
    if precision == "date" and isinstance(due, datetime):
        due = due.date()
    if precision == "datetime" and due is not None and not isinstance(due, datetime):
        raise ValueError("a day-only deadline cannot claim datetime precision")

    result.update({
        "id": item.get("id"),
        "type": item.get("type", "PERSONAL_TODO"),
        "title": item.get("title"),
        "dueAt": due.isoformat() if due is not None else None,
        "duePrecision": ("datetime" if isinstance(due, datetime) else "date") if due is not None else None,
        "deadlineKnown": due is not None,
        "startsAt": result.get("plannedStartAt") if "plannedStartAt" in item else result.get("startsAt"),
        "endsAt": result.get("plannedEndAt") if "plannedEndAt" in item else result.get("endsAt"),
        "scheduledDate": result.get("scheduledDate"),
        "completed": item.get("completed", False),
        "inLibrary": item.get("inLibrary", False),
        "raw": deepcopy(item.get("raw", item)),
    })
    return result
