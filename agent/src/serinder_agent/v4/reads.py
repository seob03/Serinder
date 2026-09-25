"""v4의 typed read와 조회 범위 증명.

조회 결과가 비어 있다는 사실과 조회 자체가 실패했다는 사실을 반드시 구분한다.
백엔드 DTO의 날짜 필드는 의미가 확정된 경우에만 deadline으로 승격한다.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr, field_validator, model_validator

from ..backend_client import BackendError
from ..models import PlannerRange
from .backend_adapter import AdapterResult
from .models import StrictModel


class PlannerReadQuery(StrictModel):
    mode: Literal["todos", "schedule"]
    start: datetime
    end: datetime
    completion_filter: Literal[
        "incomplete_only", "completed_only", "all"
    ] = "incomplete_only"
    course_ids: list[StrictStr] | None = None
    title_query: StrictStr | None = None
    include_undated: StrictBool = True

    @field_validator("start", "end")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("planner read range must use timezone-aware datetimes")
        return value

    @model_validator(mode="after")
    def validate_order(self) -> "PlannerReadQuery":
        if self.end <= self.start:
            raise ValueError("planner read range end must be after start")
        return self


class AcademicReadQuery(StrictModel):
    operation: Literal["list", "search", "detail", "course_context", "sync_status"]
    query: StrictStr | None = None
    course_id: StrictStr | None = None
    course_name: StrictStr | None = None
    notice_id: StrictStr | None = None
    external_id: StrictStr | None = None
    period_start: datetime | None = None
    period_end: datetime | None = None
    top_k: StrictInt = Field(default=6, ge=1, le=20)


class Provenance(StrictModel):
    source_kind: Literal["user", "academic_notice", "conversation", "backend"]
    source_id: StrictStr = Field(min_length=1)
    semantic: Literal["deadline", "original_date", "planned_time"]
    value: StrictStr = Field(min_length=1)


class TodoFact(StrictModel):
    fact_kind: Literal["todo"] = "todo"
    id: StrictStr
    type: StrictStr
    title: StrictStr
    effective_start: StrictStr | None = None
    original_start: StrictStr | None = None
    original_end: StrictStr | None = None
    scheduled_date: StrictStr | None = None
    planned_start: StrictStr | None = None
    planned_end: StrictStr | None = None
    in_library: StrictBool = False
    completed: StrictBool = False
    all_day: StrictBool = False
    course_id: StrictStr | None = None
    course_name: StrictStr | None = None
    deadline: StrictStr | None = None
    deadline_certainty: Literal["known", "unknown"] = "unknown"
    provenance: Provenance | None = None


class NoticeFact(StrictModel):
    fact_kind: Literal["notice"] = "notice"
    id: StrictStr
    title: StrictStr
    body: StrictStr | None = None
    course_id: StrictStr | None = None
    course_name: StrictStr | None = None
    author: StrictStr | None = None
    published_at: StrictStr | None = None
    external_id: StrictStr | None = None
    source_url: StrictStr | None = None


class SyncStatusFact(StrictModel):
    fact_kind: Literal["sync_status"] = "sync_status"
    last_synced_at: StrictStr | None = None
    notice_count: StrictInt = Field(default=0, ge=0)


class ReadCoverage(StrictModel):
    complete: StrictBool
    collections: list[StrictStr] = Field(default_factory=list)
    period_start: datetime | None = None
    period_end: datetime | None = None
    logical_reads: StrictInt = Field(default=1, ge=0)
    physical_reads: StrictInt = Field(default=0, ge=0)


class ReadResult(StrictModel):
    status: Literal["success", "failed"]
    items: list[TodoFact | NoticeFact | SyncStatusFact] = Field(default_factory=list)
    error_code: StrictStr | None = None
    coverage: ReadCoverage
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def normalize_todo(raw: dict[str, Any], provenance: Provenance | None) -> TodoFact:
    """CalendarItemResponse를 의미를 과장하지 않는 Todo fact로 바꾼다."""

    original_start = _string_or_none(
        raw.get("originalStartsAt") or raw.get("dueAt") or raw.get("startsAt")
    )
    deadline = None
    deadline_certainty: Literal["known", "unknown"] = "unknown"
    if provenance is not None and provenance.semantic == "deadline":
        deadline = provenance.value
        deadline_certainty = "known"
    elif raw.get("deadlineKnown") is True and raw.get("dueAt"):
        deadline = str(raw["dueAt"])
        deadline_certainty = "known"

    return TodoFact(
        id=str(raw.get("id") or ""),
        type=str(raw.get("type") or "TODO"),
        title=str(raw.get("title") or ""),
        effective_start=_string_or_none(raw.get("startsAt")),
        original_start=original_start,
        original_end=_string_or_none(raw.get("endsAt")),
        scheduled_date=_string_or_none(raw.get("scheduledDate")),
        planned_start=_string_or_none(raw.get("plannedStartAt")),
        planned_end=_string_or_none(raw.get("plannedEndAt")),
        in_library=bool(raw.get("inLibrary", False)),
        completed=bool(raw.get("completed", False)),
        all_day=bool(raw.get("allDay", False)),
        course_id=_string_or_none(raw.get("courseId")),
        course_name=_string_or_none(raw.get("courseName")),
        deadline=deadline,
        deadline_certainty=deadline_certainty,
        provenance=provenance,
    )


async def read_planner(query: PlannerReadQuery, client: Any) -> ReadResult:
    """시간표와 보관함을 한 logical read로 읽고 typed fact로 정규화한다."""

    coverage = ReadCoverage(
        complete=False,
        collections=["scheduled", "library"],
        period_start=query.start,
        period_end=query.end,
        logical_reads=1,
        physical_reads=0,
    )
    try:
        response = await client.get_planner_items(
            PlannerRange(start=query.start, end=query.end),
            include_completed=query.completion_filter != "incomplete_only",
            course_ids=query.course_ids,
        )
        adapter_result = _as_adapter_result(response)
        coverage = coverage.model_copy(update={
            "physical_reads": adapter_result.physical_reads,
        })
        payload = adapter_result.data
        if not isinstance(payload, dict):
            raise BackendError(
                "INVALID_BACKEND_RESPONSE",
                "일정 응답 형식이 올바르지 않습니다.",
            )
        scheduled = payload.get("scheduled")
        library = payload.get("library")
        if not isinstance(scheduled, list) or not isinstance(library, list):
            raise BackendError(
                "INVALID_BACKEND_RESPONSE",
                "일정 응답 형식이 올바르지 않습니다.",
            )

        facts_by_key: dict[tuple[str, str], TodoFact] = {}
        for collection, records in (("scheduled", scheduled), ("library", library)):
            for raw in records:
                if not isinstance(raw, dict) or not _matches_mode(raw, query.mode):
                    continue
                fact = normalize_todo(raw, provenance=None)
                if (
                    query.course_ids
                    and fact.type == "IMPORTED_EVENT"
                    and fact.course_id not in query.course_ids
                ):
                    continue
                if not _matches_completed(fact, query.completion_filter):
                    continue
                if query.title_query and not _matches_title(fact.title, query.title_query):
                    continue
                if not _is_in_scope(fact, query, collection):
                    continue
                key = (fact.type, fact.id)
                current = facts_by_key.get(key)
                if current is None or _fact_priority(fact) > _fact_priority(current):
                    facts_by_key[key] = fact

        coverage = coverage.model_copy(update={"complete": True})
        return ReadResult(
            status="success",
            items=list(facts_by_key.values()),
            coverage=coverage,
        )
    except BackendError as exc:
        return ReadResult(
            status="failed",
            items=[],
            error_code=exc.code,
            coverage=coverage,
        )
    except (TypeError, ValueError):
        return ReadResult(
            status="failed",
            items=[],
            error_code="INVALID_BACKEND_RESPONSE",
            coverage=coverage,
        )


async def read_academic(query: AcademicReadQuery, client: Any) -> ReadResult:
    """저장된 학사 데이터만 읽고 공지 fact 또는 동기화 상태를 반환한다."""

    collection = "notices" if query.operation != "sync_status" else "sync_status"
    coverage = ReadCoverage(
        complete=False,
        collections=[collection],
        period_start=query.period_start,
        period_end=query.period_end,
        logical_reads=1,
        physical_reads=0,
    )
    try:
        response = await _dispatch_academic(query, client)
        adapter_result = _as_adapter_result(response)
        coverage = coverage.model_copy(update={
            "physical_reads": adapter_result.physical_reads,
        })
        items = _normalize_academic_items(query, adapter_result.data)
        coverage = coverage.model_copy(update={"complete": True})
        return ReadResult(status="success", items=items, coverage=coverage)
    except BackendError as exc:
        return ReadResult(
            status="failed",
            items=[],
            error_code=exc.code,
            coverage=coverage,
        )
    except (TypeError, ValueError):
        return ReadResult(
            status="failed",
            items=[],
            error_code="INVALID_BACKEND_RESPONSE",
            coverage=coverage,
        )


async def _dispatch_academic(query: AcademicReadQuery, client: Any) -> Any:
    if query.operation == "list":
        return await client.list_notices()
    if query.operation == "search":
        if not query.query:
            raise BackendError("INVALID_QUERY", "공지 검색어를 입력해 주세요.")
        return await client.search_notices(
            query=query.query,
            course_id=query.course_id,
            date_from=_date_string(query.period_start),
            date_to=_date_string(query.period_end),
            top_k=query.top_k,
        )
    if query.operation == "detail":
        return await client.notice_detail(
            notice_id=query.notice_id,
            external_id=query.external_id,
        )
    if query.operation == "course_context":
        return await client.course_context(
            course_id=query.course_id,
            course_name=query.course_name,
        )
    return await client.sync_status()


def _normalize_academic_items(
    query: AcademicReadQuery,
    payload: Any,
) -> list[NoticeFact | SyncStatusFact]:
    if query.operation == "sync_status":
        if not isinstance(payload, dict):
            raise BackendError("INVALID_BACKEND_RESPONSE", "동기화 응답 형식이 올바르지 않습니다.")
        return [SyncStatusFact(
            last_synced_at=_string_or_none(payload.get("lastSyncedAt")),
            notice_count=int(payload.get("noticeCount") or 0),
        )]

    if query.operation == "detail":
        records = [payload]
    elif query.operation == "course_context":
        records = payload.get("notices") if isinstance(payload, dict) else None
    else:
        records = payload.get("notices") if isinstance(payload, dict) else None
    if not isinstance(records, list) or any(not isinstance(record, dict) for record in records):
        raise BackendError("INVALID_BACKEND_RESPONSE", "공지 응답 형식이 올바르지 않습니다.")
    return [_normalize_notice(record) for record in records]


def _normalize_notice(raw: dict[str, Any]) -> NoticeFact:
    return NoticeFact(
        id=str(raw.get("id") or raw.get("externalId") or ""),
        title=str(raw.get("title") or ""),
        body=_string_or_none(raw.get("body")),
        course_id=_string_or_none(raw.get("courseId")),
        course_name=_string_or_none(raw.get("courseName")),
        author=_string_or_none(raw.get("author")),
        published_at=_string_or_none(raw.get("publishedAt")),
        external_id=_string_or_none(raw.get("externalId")),
        source_url=_string_or_none(raw.get("sourceUrl")),
    )


def _as_adapter_result(response: Any) -> AdapterResult:
    if isinstance(response, AdapterResult):
        return response
    return AdapterResult(data=response, physical_reads=1)


def _matches_mode(raw: dict[str, Any], mode: str) -> bool:
    if mode == "schedule":
        return not bool(raw.get("inLibrary", False))
    return str(raw.get("type") or "").upper() in {
        "TODO",
        "PERSONAL_TODO",
        "IMPORTED_EVENT",
    }


def _matches_completed(fact: TodoFact, completion_filter: str) -> bool:
    if completion_filter == "completed_only":
        return fact.completed
    if completion_filter == "incomplete_only":
        return not fact.completed
    return True


def _matches_title(title: str, title_query: str) -> bool:
    tokens = [token.casefold() for token in title_query.split() if token.strip()]
    haystack = title.casefold()
    return bool(tokens) and all(token in haystack for token in tokens)


def _is_in_scope(fact: TodoFact, query: PlannerReadQuery, collection: str) -> bool:
    # 보관함 대체 날짜만으로 날짜 유무를 추정할 수 없다. 사용자가 미배치 항목을
    # 포함하라고 한 경우에는 백엔드가 반환한 보관함 전체를 유지한다.
    if collection == "library" or fact.in_library:
        return bool(query.include_undated and query.mode == "todos")
    candidate = fact.planned_start or fact.effective_start or fact.original_start
    parsed = _parse_datetime(candidate)
    if parsed is None:
        return query.include_undated and query.mode == "todos"
    return query.start <= parsed < query.end


def _fact_priority(fact: TodoFact) -> tuple[int, int]:
    return (0 if fact.in_library else 1, 1 if fact.planned_start else 0)


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _date_string(value: datetime | None) -> str | None:
    return value.date().isoformat() if value else None


def _string_or_none(value: Any) -> str | None:
    return None if value is None else str(value)
