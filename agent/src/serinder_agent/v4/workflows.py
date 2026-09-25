"""등록된 v4 workflow의 결정적 context 수집 단계."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, StrictBool, StrictInt, StrictStr

from ..backend_client import BackendError
from ..todo_resolver import rank_todo_candidates
from .models import (
    TARGETED_TODO_CHANGE_REQUEST_TYPES,
    CreateTodoRequest,
    ListNoticesRequest,
    ListScheduleRequest,
    ListTodosRequest,
    Request,
    SearchNoticesRequest,
)
from .reads import (
    AcademicReadQuery,
    NoticeFact,
    PlannerReadQuery,
    ReadResult,
    read_academic,
    read_planner,
)
from .registry import WorkflowId
from .routing import route_request
from .models import StrictModel


class RunTrace(StrictModel):
    """논리 workflow 비용과 물리 호출 비용을 섞지 않는 실행 계측."""

    model_calls: StrictInt = Field(default=0, ge=0)
    composer_calls: StrictInt = Field(default=0, ge=0)
    analyzer_calls: StrictInt = Field(default=0, ge=0)
    logical_reads: StrictInt = Field(default=0, ge=0)
    physical_reads: StrictInt = Field(default=0, ge=0)
    prompt_tokens: StrictInt = Field(default=0, ge=0)
    completion_tokens: StrictInt = Field(default=0, ge=0)


class Candidate(StrictModel):
    """내부 대상 ID와 사용자에게 전달할 일회성 선택 token의 매핑."""

    selection_token: StrictStr = Field(min_length=1)
    backend_id: StrictStr = Field(min_length=1)
    title: StrictStr = Field(min_length=1)
    due_date: StrictStr | None = None
    placement_date: StrictStr | None = None
    course_name: StrictStr | None = None
    planned_start: StrictStr | None = None
    planned_end: StrictStr | None = None
    completed: StrictBool = False


class NoticeTaskEvidence(StrictModel):
    """검증된 공지 ref와 마감 근거를 변경 준비까지 보존한다."""

    notice_ref: StrictStr = Field(min_length=1)
    title: StrictStr = Field(min_length=1)
    deadline: StrictStr = Field(min_length=1)
    evidence_quote: StrictStr = Field(min_length=1)
    course_name: StrictStr | None = None


class WorkflowContext(StrictModel):
    reference_now: datetime
    timezone: StrictStr = "Asia/Seoul"
    candidates: list[Candidate] = Field(default_factory=list)
    read_results: list[ReadResult] = Field(default_factory=list)
    notice_tasks: list[NoticeTaskEvidence] = Field(default_factory=list)


class GatherOutcome(StrictModel):
    status: Literal["success", "failed", "needs_input", "unsupported"]
    workflow_id: WorkflowId | None = None
    read_result: ReadResult | None = None
    candidates: list[Candidate] = Field(default_factory=list)
    prompt: StrictStr | None = None
    missing_fields: list[StrictStr] = Field(default_factory=list)
    period_label: StrictStr | None = None
    completion_filter: Literal[
        "incomplete_only", "completed_only", "all"
    ] | None = None
    timezone: StrictStr = "Asia/Seoul"
    trace: RunTrace = Field(default_factory=RunTrace)


class PeriodResolutionError(ValueError):
    pass


async def gather(
    request: Request,
    context: WorkflowContext,
    client: Any,
) -> GatherOutcome:
    """Request 종류에 해당하는 read 하나만 실행한다."""

    decision = route_request(request)
    if decision.route == "needs_input":
        return GatherOutcome(
            status="needs_input",
            workflow_id=decision.workflow_id,
            missing_fields=decision.missing_fields,
            prompt=_missing_prompt(decision.missing_fields),
            timezone=context.timezone,
        )
    if decision.route != "fixed" or decision.workflow_id is None:
        return GatherOutcome(
            status="unsupported",
            workflow_id=decision.workflow_id,
            prompt="이 요청은 아직 지원하지 않아요.",
            timezone=context.timezone,
        )

    period_label = None
    completion_filter = None
    try:
        if isinstance(request, CreateTodoRequest):
            return GatherOutcome(
                status="success",
                workflow_id=decision.workflow_id,
                timezone=context.timezone,
            )
        if isinstance(request, TARGETED_TODO_CHANGE_REQUEST_TYPES):
            source = await client.list_todo_candidates()
            ranked = rank_todo_candidates(
                source.data,
                query=request.inputs.target_query,
            )
            source_items = (
                source.data.get("items", [])
                if isinstance(source.data, dict)
                else source.data
            )
            source_by_id = {
                str(item.get("id") or item.get("itemId")): item
                for item in source_items
                if isinstance(item, dict) and (item.get("id") or item.get("itemId"))
            }
            candidates = [
                _candidate_from_ranked(
                    {**source_by_id.get(str(item.get("id")), {}), **item},
                    timezone_name=context.timezone,
                )
                for item in ranked.get("candidates", [])
                if isinstance(item, dict)
            ]
            return GatherOutcome(
                status="success",
                workflow_id=decision.workflow_id,
                candidates=candidates,
                timezone=context.timezone,
                trace=RunTrace(logical_reads=1, physical_reads=source.physical_reads),
            )
        if isinstance(request, (ListTodosRequest, ListScheduleRequest)):
            period = request.inputs.period
            start, end = resolve_period(period, context.reference_now, context.timezone)
            is_todos = isinstance(request, ListTodosRequest)
            if is_todos:
                period_label = _todo_period_label(period)
                completion_filter = request.inputs.completion_filter
            result = await read_planner(
                PlannerReadQuery(
                    mode="todos" if is_todos else "schedule",
                    start=start,
                    end=end,
                    completion_filter=(
                        request.inputs.completion_filter if is_todos else "incomplete_only"
                    ),
                    title_query=request.inputs.title_query if is_todos else None,
                    include_undated=request.inputs.include_undated if is_todos else False,
                ),
                client,
            )
            course_query = request.inputs.course_query
            if course_query and result.status == "success":
                result = _filter_course(result, course_query)
        elif isinstance(request, (ListNoticesRequest, SearchNoticesRequest)):
            start, end = _optional_period(
                request.inputs.period,
                context.reference_now,
                context.timezone,
            )
            if isinstance(request, SearchNoticesRequest):
                result = await read_academic(
                    AcademicReadQuery(
                        operation="search",
                        query=request.inputs.query,
                        period_start=start,
                        period_end=end,
                    ),
                    client,
                )
            else:
                result = await read_academic(
                    AcademicReadQuery(
                        operation="list",
                        period_start=start,
                        period_end=end,
                    ),
                    client,
                )
            course_query = request.inputs.course_query
            if course_query and result.status == "success":
                result = _filter_course(result, course_query)
        else:
            return GatherOutcome(
                status="unsupported",
                workflow_id=decision.workflow_id,
                prompt="이 변경 workflow의 context 수집은 아직 준비 중이에요.",
                timezone=context.timezone,
            )
    except PeriodResolutionError:
        return GatherOutcome(
            status="needs_input",
            workflow_id=decision.workflow_id,
            prompt="조회할 기간을 날짜로 알려주세요.",
            missing_fields=["inputs.period"],
            timezone=context.timezone,
        )
    except BackendError:
        return GatherOutcome(
            status="failed",
            workflow_id=decision.workflow_id,
            timezone=context.timezone,
            trace=RunTrace(logical_reads=1),
        )
    except (KeyError, TypeError, ValueError):
        return GatherOutcome(
            status="failed",
            workflow_id=decision.workflow_id,
            timezone=context.timezone,
            trace=RunTrace(logical_reads=1),
        )

    trace = RunTrace(
        logical_reads=result.coverage.logical_reads,
        physical_reads=result.coverage.physical_reads,
    )
    return GatherOutcome(
        status="success" if result.status == "success" else "failed",
        workflow_id=decision.workflow_id,
        read_result=result,
        timezone=context.timezone,
        trace=trace,
        period_label=period_label,
        completion_filter=completion_filter,
    )


def _candidate_from_ranked(
    raw: dict[str, Any],
    *,
    timezone_name: str = "Asia/Seoul",
) -> Candidate:
    choice = int(raw.get("choice") or 0)
    return candidate_from_backend(
        raw,
        selection_token=f"candidate-{choice}",
        backend_id=str(raw["id"]),
        timezone_name=timezone_name,
    )


def candidate_from_backend(
    raw: dict[str, Any],
    *,
    selection_token: str,
    backend_id: str,
    timezone_name: str = "Asia/Seoul",
) -> Candidate:
    """백엔드의 Todo 표현을 승인·실행·검증이 공유하는 snapshot으로 만든다."""

    return Candidate(
        selection_token=selection_token,
        backend_id=backend_id,
        title=str(raw.get("title") or "제목 없는 Todo"),
        due_date=_local_date(
            raw.get("originalStartsAt") or raw.get("dueAt"),
            timezone_name,
        ),
        placement_date=_local_date(raw.get("scheduledDate"), timezone_name),
        course_name=_string_or_none(raw.get("courseName") or raw.get("subject")),
        planned_start=_string_or_none(raw.get("plannedStartAt")),
        planned_end=_string_or_none(raw.get("plannedEndAt")),
        completed=bool(raw.get("completed", False)),
    )


def _local_date(value: Any, timezone_name: str) -> str | None:
    if value is None:
        return None
    text = str(value)
    try:
        if len(text) == 10:
            return date.fromisoformat(text).isoformat()
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(ZoneInfo(timezone_name))
        return parsed.date().isoformat()
    except (ValueError, ZoneInfoNotFoundError):
        return text


def _string_or_none(value: Any) -> str | None:
    return None if value is None else str(value)


def resolve_period(
    period: str | None,
    reference_now: datetime,
    timezone_name: str,
) -> tuple[datetime, datetime]:
    """제한된 기간 표현을 요청의 기준 시각으로 결정한다."""

    try:
        zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise PeriodResolutionError("unknown timezone") from exc
    current = reference_now.astimezone(zone)
    normalized = "".join((period or "이번 주").strip().casefold().split())
    today = current.date()
    week_start = today - timedelta(days=today.weekday())

    if normalized in {"이번주", "thisweek"}:
        return _day_start(week_start, zone), _day_start(week_start + timedelta(days=7), zone)
    if normalized in {"다음주", "nextweek"}:
        start = week_start + timedelta(days=7)
        return _day_start(start, zone), _day_start(start + timedelta(days=7), zone)
    if normalized in {"오늘", "today"}:
        return _day_start(today, zone), _day_start(today + timedelta(days=1), zone)
    if normalized in {"내일", "tomorrow"}:
        start = today + timedelta(days=1)
        return _day_start(start, zone), _day_start(start + timedelta(days=1), zone)
    if normalized in {"이번달", "thismonth"}:
        start = today.replace(day=1)
        end = date(start.year + (start.month == 12), 1 if start.month == 12 else start.month + 1, 1)
        return _day_start(start, zone), _day_start(end, zone)
    try:
        exact = date.fromisoformat((period or "").strip())
    except ValueError as exc:
        raise PeriodResolutionError("unsupported period") from exc
    return _day_start(exact, zone), _day_start(exact + timedelta(days=1), zone)


def _todo_period_label(period: str | None) -> str | None:
    normalized = "".join((period or "이번 주").strip().casefold().split())
    return "이번 주" if normalized in {"이번주", "thisweek"} else None


def _optional_period(
    period: str | None,
    reference_now: datetime,
    timezone_name: str,
) -> tuple[datetime | None, datetime | None]:
    if period is None:
        return None, None
    return resolve_period(period, reference_now, timezone_name)


def _day_start(value: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(value, time.min, tzinfo=zone)


def _filter_course(result: ReadResult, query: str) -> ReadResult:
    needle = query.strip().casefold()
    items = [
        item for item in result.items
        if needle in str(getattr(item, "course_name", None) or "").casefold()
        or needle == str(getattr(item, "course_id", None) or "").casefold()
    ]
    return result.model_copy(update={"items": items})


def _missing_prompt(fields: list[str]) -> str:
    if any(field.endswith("period") for field in fields):
        return "조회할 기간을 알려주세요."
    return "요청을 처리하려면 정보가 더 필요해요."


__all__ = [
    "Candidate",
    "GatherOutcome",
    "NoticeTaskEvidence",
    "RunTrace",
    "WorkflowContext",
    "gather",
    "resolve_period",
]
