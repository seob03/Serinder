"""사용자 요청과 수집된 context로 실행 전 ChangeSet을 준비한다."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import hashlib
import json
from typing import Annotated, Literal, TypeAlias, Union
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, StrictBool, StrictInt, StrictStr

from .models import (
    ClearScheduleRequest,
    CreateTodoRequest,
    CreateTodosFromNoticesRequest,
    Deadline,
    DefaultValue,
    DeleteTodoRequest,
    MoveScheduleRequest,
    Request,
    ResizeScheduleRequest,
    ScheduledTiming,
    SetScheduleRequest,
    StrictModel,
    UpdateTodoRequest,
)
from .prompts import notice_extraction_messages
from .reads import NoticeFact
from .workflows import Candidate, NoticeTaskEvidence, WorkflowContext


class CandidateTarget(StrictModel):
    kind: Literal["candidate"] = "candidate"
    candidate_ref: StrictStr = Field(min_length=1)


class OperationResultTarget(StrictModel):
    kind: Literal["operation_result"] = "operation_result"
    operation_result: StrictStr = Field(min_length=1)


Target: TypeAlias = Annotated[
    Union[CandidateTarget, OperationResultTarget],
    Field(discriminator="kind"),
]


class TodoCreateOperation(StrictModel):
    id: StrictStr = Field(min_length=1)
    kind: Literal["todo_create"] = "todo_create"
    title: StrictStr = Field(min_length=1)
    subject: StrictStr | None = None
    original_date: StrictStr | None = None
    deadline: Deadline | None = None


class TodoUpdateOperation(StrictModel):
    id: StrictStr = Field(min_length=1)
    kind: Literal["todo_update"] = "todo_update"
    target: CandidateTarget
    title: StrictStr | None = None
    subject: StrictStr | None = None
    due_date: StrictStr | None = None
    completed: StrictBool | None = None


class TodoDeleteOperation(StrictModel):
    id: StrictStr = Field(min_length=1)
    kind: Literal["todo_delete"] = "todo_delete"
    target: CandidateTarget


class ScheduleSetOperation(StrictModel):
    id: StrictStr = Field(min_length=1)
    kind: Literal["schedule_set"] = "schedule_set"
    target: Target
    start: StrictStr = Field(min_length=1)
    end: StrictStr = Field(min_length=1)


class SchedulePlaceOperation(StrictModel):
    id: StrictStr = Field(min_length=1)
    kind: Literal["schedule_place"] = "schedule_place"
    target: CandidateTarget
    date: StrictStr = Field(min_length=1)


class ScheduleClearOperation(StrictModel):
    id: StrictStr = Field(min_length=1)
    kind: Literal["schedule_clear"] = "schedule_clear"
    target: CandidateTarget
    mode: Literal["time_only", "move_to_library"]


Operation: TypeAlias = Annotated[
    Union[
        TodoCreateOperation,
        TodoUpdateOperation,
        TodoDeleteOperation,
        SchedulePlaceOperation,
        ScheduleSetOperation,
        ScheduleClearOperation,
    ],
    Field(discriminator="kind"),
]


class CandidatePrecondition(StrictModel):
    candidate_ref: StrictStr = Field(min_length=1)
    fingerprint: StrictStr = Field(min_length=1)


class ChangeSet(StrictModel):
    id: StrictStr = Field(default_factory=lambda: str(uuid4()), min_length=1)
    request_id: StrictStr = Field(min_length=1)
    request_revision: StrictInt = Field(ge=1)
    revision: StrictInt = Field(default=1, ge=1)
    status: Literal[
        "awaiting_approval",
        "approved",
        "executing",
        "completed",
        "partial",
        "failed",
        "unknown",
        "cancelled",
        "superseded",
        "needs_input",
        "invalid",
    ]
    operations: list[Operation] = Field(default_factory=list)
    preconditions: list[CandidatePrecondition] = Field(default_factory=list)
    defaults: list[DefaultValue] = Field(default_factory=list)
    candidate_refs: list[StrictStr] = Field(default_factory=list)
    missing_fields: list[StrictStr] = Field(default_factory=list)
    summary: StrictStr = ""
    prompt: StrictStr | None = None
    approval_digest: StrictStr = ""


class ValidationResult(StrictModel):
    status: Literal["valid", "needs_input", "invalid"]
    issue_codes: list[StrictStr] = Field(default_factory=list)


class NoticeTaskCandidate(StrictModel):
    notice_ref: StrictStr = Field(min_length=1)
    title: StrictStr = Field(min_length=1)
    deadline_text: StrictStr | None = None
    evidence_quote: StrictStr | None = None
    ambiguity: Literal["none", "missing", "ambiguous"]


class NoticeExtractionOutput(StrictModel):
    candidates: list[NoticeTaskCandidate] = Field(default_factory=list)


class ExtractionResult(StrictModel):
    status: Literal["success", "needs_input", "failed"]
    candidates: list[NoticeTaskCandidate] = Field(default_factory=list)
    tasks: list[NoticeTaskEvidence] = Field(default_factory=list)
    issue_codes: list[StrictStr] = Field(default_factory=list)


def prepare_changes(request: Request, context: WorkflowContext) -> ChangeSet:
    """쓰기 없이 승인 가능한 전체 변경안을 결정적으로 만든다."""

    base = {
        "request_id": request.request_id,
        "request_revision": request.revision,
    }
    if isinstance(request, CreateTodoRequest):
        change_set = _prepare_create(request, context, base)
    elif isinstance(request, UpdateTodoRequest):
        change_set = _prepare_update(request, context, base)
    elif isinstance(request, DeleteTodoRequest):
        change_set = _prepare_delete(request, context, base)
    elif isinstance(request, (SetScheduleRequest, MoveScheduleRequest)):
        change_set = _prepare_schedule_set(request, context, base)
    elif isinstance(request, ResizeScheduleRequest):
        change_set = _prepare_schedule_resize(request, context, base)
    elif isinstance(request, ClearScheduleRequest):
        change_set = _prepare_schedule_clear(request, context, base)
    elif isinstance(request, CreateTodosFromNoticesRequest):
        change_set = _prepare_notice_creates(request, context, base)
    else:
        return ChangeSet(
            **base,
            status="needs_input",
            prompt="이 요청의 변경안을 아직 준비할 수 없어요.",
        )

    if change_set.status == "awaiting_approval":
        change_set = change_set.model_copy(update={
            "preconditions": _candidate_preconditions(change_set, context),
        })
        validation = validate_changes(change_set, context)
        if validation.status != "valid":
            change_set = change_set.model_copy(update={
                "status": validation.status,
                "prompt": "변경안을 확정하려면 정보를 다시 확인해야 해요.",
                "approval_digest": "",
            })
        else:
            change_set = change_set.model_copy(update={
                "approval_digest": change_set_digest(change_set),
            })
    return change_set


def validate_changes(change_set: ChangeSet, context: WorkflowContext) -> ValidationResult:
    """참조, 의존 순서, 시간 형식을 코드로 검증한다."""

    if change_set.status == "needs_input":
        return ValidationResult(status="needs_input")
    issues: list[str] = []
    candidate_refs = {candidate.selection_token for candidate in context.candidates}
    prior_operations: dict[str, Operation] = {}
    seen_ids: set[str] = set()

    if not change_set.operations:
        issues.append("empty_changeset")
    for operation in change_set.operations:
        if operation.id in seen_ids:
            issues.append("duplicate_operation_id")
        seen_ids.add(operation.id)
        target = getattr(operation, "target", None)
        if isinstance(target, CandidateTarget):
            if target.candidate_ref not in candidate_refs:
                issues.append("unknown_candidate_ref")
        elif isinstance(target, OperationResultTarget):
            dependency = prior_operations.get(target.operation_result)
            if not isinstance(dependency, TodoCreateOperation):
                issues.append("invalid_operation_result_ref")
        if isinstance(operation, SchedulePlaceOperation):
            try:
                date.fromisoformat(operation.date)
            except ValueError:
                issues.append("invalid_placement_date")
        if isinstance(operation, ScheduleSetOperation):
            start = _parse_aware(operation.start)
            end = _parse_aware(operation.end)
            if start is None or end is None:
                issues.append("invalid_schedule_datetime")
            elif end <= start:
                issues.append("invalid_schedule_range")
            elif not _is_half_hour(start) or not _is_half_hour(end):
                issues.append("schedule_grid_mismatch")
        if isinstance(operation, TodoUpdateOperation) and all(
            value is None for value in (
                operation.title,
                operation.subject,
                operation.due_date,
                operation.completed,
            )
        ):
            issues.append("empty_todo_update")
        prior_operations[operation.id] = operation

    return ValidationResult(
        status="invalid" if issues else "valid",
        issue_codes=list(dict.fromkeys(issues)),
    )


async def extract_notice_tasks(
    notices: list[NoticeFact],
    request: CreateTodosFromNoticesRequest,
    model,
) -> ExtractionResult:
    """공지 원문 근거를 모델로 추출하고 ref·인용·마감 충돌을 검증한다."""

    reference_map = {
        f"notice:{index}": notice
        for index, notice in enumerate(notices, start=1)
    }
    safe_notices = [{
        "notice_ref": ref,
        "title": notice.title,
        "body": notice.body,
        "course_name": notice.course_name,
        "published_at": notice.published_at,
    } for ref, notice in reference_map.items()]
    messages = notice_extraction_messages(
        safe_notices,
        request.inputs.model_dump(mode="json"),
    )
    runnable = model.with_structured_output(NoticeExtractionOutput, method="json_schema")
    raw = await runnable.ainvoke(messages)
    output = raw if isinstance(raw, NoticeExtractionOutput) else NoticeExtractionOutput.model_validate(raw)

    fatal: list[str] = []
    needs_input: list[str] = []
    tasks: list[NoticeTaskEvidence] = []
    deadlines_by_source: dict[tuple[str, str], set[str]] = {}
    for candidate in output.candidates:
        source = reference_map.get(candidate.notice_ref)
        if source is None:
            fatal.append("unknown_notice_ref")
            continue
        quote = candidate.evidence_quote
        if quote and quote not in (source.body or ""):
            fatal.append("evidence_not_found")
        if candidate.ambiguity == "missing" or not candidate.deadline_text:
            needs_input.append("deadline_missing")
            continue
        if _parse_aware(candidate.deadline_text) is None:
            needs_input.append("deadline_unparsed")
            continue
        if not quote:
            needs_input.append("deadline_evidence_missing")
            continue
        key = (candidate.notice_ref, candidate.title.casefold())
        deadlines_by_source.setdefault(key, set()).add(candidate.deadline_text)
        tasks.append(NoticeTaskEvidence(
            notice_ref=candidate.notice_ref,
            title=candidate.title,
            deadline=candidate.deadline_text,
            evidence_quote=quote,
            course_name=source.course_name,
        ))
        if candidate.ambiguity == "ambiguous":
            needs_input.append("deadline_ambiguous")

    if any(len(values) > 1 for values in deadlines_by_source.values()):
        needs_input.append("deadline_conflict")
    if not output.candidates:
        needs_input.append("task_not_found")
    if fatal:
        return ExtractionResult(
            status="failed",
            candidates=output.candidates,
            tasks=[],
            issue_codes=list(dict.fromkeys(fatal + needs_input)),
        )
    if needs_input:
        return ExtractionResult(
            status="needs_input",
            candidates=output.candidates,
            tasks=[],
            issue_codes=list(dict.fromkeys(needs_input)),
        )
    return ExtractionResult(
        status="success",
        candidates=output.candidates,
        tasks=tasks,
    )


def _prepare_create(request: CreateTodoRequest, context: WorkflowContext, base: dict) -> ChangeSet:
    inputs = request.inputs
    if not inputs.title:
        return ChangeSet(
            **base,
            status="needs_input",
            missing_fields=["inputs.title"],
            prompt="Todo 제목을 알려주세요.",
        )
    timing = inputs.timing
    original_date = getattr(timing, "date", None)
    if original_date and not isinstance(timing, ScheduledTiming):
        try:
            today = context.reference_now.astimezone(ZoneInfo(request.timezone)).date()
            original_date = _resolve_date(original_date, today).isoformat()
        except (ValueError, ZoneInfoNotFoundError):
            return ChangeSet(**base, status="needs_input", prompt="날짜를 다시 알려주세요.")
    create = TodoCreateOperation(
        id="create",
        title=inputs.title,
        subject=inputs.subject,
        original_date=original_date,
        deadline=inputs.deadline,
    )
    if not isinstance(timing, ScheduledTiming):
        summary = inputs.title
        if original_date:
            summary += f" · 날짜 {original_date}"
        if inputs.deadline:
            summary += f" · 마감 {inputs.deadline.value}"
        return ChangeSet(
            **base,
            status="awaiting_approval",
            operations=[create],
            summary=summary,
        )
    if not timing.date or not timing.start:
        return ChangeSet(
            **base,
            status="needs_input",
            missing_fields=[
                path for value, path in (
                    (timing.date, "inputs.timing.date"),
                    (timing.start, "inputs.timing.start"),
                ) if not value
            ],
            prompt="시간표에 배치할 날짜와 시작 시간을 알려주세요.",
        )
    start = _local_datetime(timing.date, timing.start, request.timezone, context.reference_now)
    if start is None:
        return ChangeSet(
            **base,
            status="needs_input",
            missing_fields=["inputs.timing.date", "inputs.timing.start"],
            prompt="날짜와 시작 시간을 다시 알려주세요.",
        )
    create = create.model_copy(update={"original_date": start.date().isoformat()})
    if not _is_half_hour(start):
        return ChangeSet(
            **base,
            status="needs_input",
            missing_fields=["inputs.timing.start"],
            prompt="현재 시간표는 30분 단위예요. 가능한 시작 시간을 다시 선택해 주세요.",
        )
    duration = timing.duration_minutes or 60
    end = start + timedelta(minutes=duration)
    if not _is_half_hour(end):
        return ChangeSet(
            **base,
            status="needs_input",
            missing_fields=["inputs.timing.duration_minutes"],
            prompt="현재 시간표는 30분 단위예요. 가능한 종료 시간이 되도록 길이를 알려주세요.",
        )
    defaults = [] if timing.duration_minutes is not None else [
        DefaultValue(field="duration_minutes", value=60),
    ]
    schedule = ScheduleSetOperation(
        id="schedule",
        target=OperationResultTarget(operation_result=create.id),
        start=start.isoformat(),
        end=end.isoformat(),
    )
    default_label = " · 기본 1시간" if defaults else ""
    return ChangeSet(
        **base,
        status="awaiting_approval",
        operations=[create, schedule],
        defaults=defaults,
        summary=(
            f"{inputs.title} · {start.date().isoformat()} "
            f"{start.strftime('%H:%M')}–{end.strftime('%H:%M')}{default_label}"
        ),
    )


def _prepare_update(request: UpdateTodoRequest, context: WorkflowContext, base: dict) -> ChangeSet:
    target = _resolve_candidate(request.inputs.target_query, context)
    if isinstance(target, list):
        return _selection_change_set(base, target)
    if target is None:
        return ChangeSet(**base, status="needs_input", prompt="수정할 Todo를 찾지 못했어요.")
    if request.inputs.date is not None and request.inputs.date_role is None:
        return ChangeSet(
            **base,
            status="needs_input",
            missing_fields=["inputs.date_role"],
            prompt="변경할 날짜가 마감일인지 시간표 배치일인지 알려주세요.",
        )
    if request.inputs.date is None and request.inputs.date_role is not None:
        return ChangeSet(
            **base,
            status="needs_input",
            missing_fields=["inputs.date"],
            prompt="변경할 날짜를 알려주세요.",
        )
    date_value = request.inputs.date
    if date_value:
        try:
            today = context.reference_now.astimezone(ZoneInfo(request.timezone)).date()
            date_value = _resolve_date(date_value, today).isoformat()
        except (ValueError, ZoneInfoNotFoundError):
            return ChangeSet(
                **base,
                status="needs_input",
                missing_fields=["inputs.date"],
                prompt="변경할 날짜를 다시 알려주세요.",
            )
    target_ref = CandidateTarget(candidate_ref=target.selection_token)
    operations: list[Operation] = []
    due_date = date_value if request.inputs.date_role == "deadline" else None
    if any(value is not None for value in (
        request.inputs.title,
        request.inputs.subject,
        due_date,
        request.inputs.completed,
    )):
        operations.append(TodoUpdateOperation(
            id="update",
            target=target_ref,
            title=request.inputs.title,
            subject=request.inputs.subject,
            due_date=due_date,
            completed=request.inputs.completed,
        ))
    if date_value is not None and request.inputs.date_role == "placement":
        operations.append(SchedulePlaceOperation(
            id="place",
            target=target_ref,
            date=date_value,
        ))
    descriptions = []
    if request.inputs.title is not None:
        descriptions.append(f"제목 → {request.inputs.title}")
    if request.inputs.subject is not None:
        descriptions.append(f"과목 → {request.inputs.subject}")
    if due_date is not None:
        descriptions.append(f"마감일 → {due_date}")
    if date_value is not None and request.inputs.date_role == "placement":
        descriptions.append(f"배치일 → {date_value}")
    if request.inputs.completed is not None:
        descriptions.append("상태 → 완료" if request.inputs.completed else "상태 → 미완료")
    return ChangeSet(
        **base,
        status="awaiting_approval",
        operations=operations,
        summary=f"{target.title} 수정 · " + " · ".join(descriptions),
    )


def _prepare_delete(request: DeleteTodoRequest, context: WorkflowContext, base: dict) -> ChangeSet:
    target = _resolve_candidate(request.inputs.target_query, context)
    if isinstance(target, list):
        return _selection_change_set(base, target)
    if target is None:
        return ChangeSet(**base, status="needs_input", prompt="삭제할 Todo를 찾지 못했어요.")
    return ChangeSet(
        **base,
        status="awaiting_approval",
        operations=[TodoDeleteOperation(
            id="delete",
            target=CandidateTarget(candidate_ref=target.selection_token),
        )],
        summary=f"{target.title} 삭제",
    )


def _prepare_schedule_set(
    request: SetScheduleRequest | MoveScheduleRequest,
    context: WorkflowContext,
    base: dict,
) -> ChangeSet:
    target = _resolve_candidate(request.inputs.target_query, context)
    if isinstance(target, list):
        return _selection_change_set(base, target)
    if target is None:
        return ChangeSet(**base, status="needs_input", prompt="배치할 Todo를 찾지 못했어요.")
    try:
        today = context.reference_now.astimezone(ZoneInfo(request.timezone)).date()
        placement_date = _resolve_date(request.inputs.date or "", today).isoformat()
    except (ValueError, ZoneInfoNotFoundError):
        return ChangeSet(
            **base,
            status="needs_input",
            missing_fields=["inputs.date"],
            prompt="배치할 날짜를 다시 알려주세요.",
        )
    if request.inputs.start is None:
        return ChangeSet(
            **base,
            status="awaiting_approval",
            operations=[SchedulePlaceOperation(
                id="place",
                target=CandidateTarget(candidate_ref=target.selection_token),
                date=placement_date,
            )],
            summary=f"{target.title} · 배치일 → {placement_date}",
        )
    start = _local_datetime(
        placement_date,
        request.inputs.start,
        request.timezone,
        context.reference_now,
    )
    if start is None or not _is_half_hour(start):
        return ChangeSet(
            **base,
            status="needs_input",
            prompt="현재 시간표는 30분 단위예요. 날짜와 시작 시간을 다시 선택해 주세요.",
        )
    duration = request.inputs.duration_minutes or _candidate_duration(target) or 60
    end = start + timedelta(minutes=duration)
    if not _is_half_hour(end):
        return ChangeSet(
            **base,
            status="needs_input",
            prompt="현재 시간표는 30분 단위예요. 가능한 작업 길이를 다시 선택해 주세요.",
        )
    defaults = []
    if request.inputs.duration_minutes is None and _candidate_duration(target) is None:
        defaults.append(DefaultValue(field="duration_minutes", value=60))
    return ChangeSet(
        **base,
        status="awaiting_approval",
        operations=[ScheduleSetOperation(
            id="schedule",
            target=CandidateTarget(candidate_ref=target.selection_token),
            start=start.isoformat(),
            end=end.isoformat(),
        )],
        defaults=defaults,
        summary=f"{target.title} · {start.strftime('%Y-%m-%d %H:%M')}–{end.strftime('%H:%M')}",
    )


def _prepare_schedule_resize(
    request: ResizeScheduleRequest,
    context: WorkflowContext,
    base: dict,
) -> ChangeSet:
    target = _resolve_candidate(request.inputs.target_query, context)
    if isinstance(target, list):
        return _selection_change_set(base, target)
    if target is None or not target.planned_start:
        return ChangeSet(**base, status="needs_input", prompt="현재 배치 시간을 먼저 확인해야 해요.")
    start = _parse_aware(target.planned_start)
    if start is None:
        return ChangeSet(**base, status="needs_input", prompt="현재 배치 시간을 다시 확인해야 해요.")
    if request.inputs.duration_minutes is None:
        return ChangeSet(**base, status="needs_input", prompt="변경할 작업 길이를 알려주세요.")
    end = start + timedelta(minutes=request.inputs.duration_minutes)
    if not _is_half_hour(end):
        return ChangeSet(
            **base,
            status="needs_input",
            prompt="현재 시간표는 30분 단위예요. 가능한 작업 길이를 다시 선택해 주세요.",
        )
    return ChangeSet(
        **base,
        status="awaiting_approval",
        operations=[ScheduleSetOperation(
            id="schedule",
            target=CandidateTarget(candidate_ref=target.selection_token),
            start=start.isoformat(),
            end=end.isoformat(),
        )],
        summary=f"{target.title} · 길이 {request.inputs.duration_minutes}분",
    )


def _prepare_schedule_clear(
    request: ClearScheduleRequest,
    context: WorkflowContext,
    base: dict,
) -> ChangeSet:
    target = _resolve_candidate(request.inputs.target_query, context)
    if isinstance(target, list):
        return _selection_change_set(base, target)
    if target is None:
        return ChangeSet(**base, status="needs_input", prompt="시간을 해제할 Todo를 찾지 못했어요.")
    if request.inputs.mode is None:
        return ChangeSet(
            **base,
            status="needs_input",
            prompt="시간만 해제할지 보관함으로 옮길지 알려주세요.",
        )
    return ChangeSet(
        **base,
        status="awaiting_approval",
        operations=[ScheduleClearOperation(
            id="clear_schedule",
            target=CandidateTarget(candidate_ref=target.selection_token),
            mode=request.inputs.mode,
        )],
        summary=(
            f"{target.title} 시간만 해제"
            if request.inputs.mode == "time_only"
            else f"{target.title} 보관함으로 이동"
        ),
    )


def _prepare_notice_creates(
    request: CreateTodosFromNoticesRequest,
    context: WorkflowContext,
    base: dict,
) -> ChangeSet:
    tasks = context.notice_tasks
    if request.inputs.requested_title:
        needle = request.inputs.requested_title.casefold()
        tasks = [task for task in tasks if needle in task.title.casefold()]
    if not tasks:
        return ChangeSet(
            **base,
            status="needs_input",
            prompt="Todo로 만들 공지와 마감 근거를 먼저 확인해야 해요.",
        )
    operations: list[Operation] = []
    for index, task in enumerate(tasks, start=1):
        parsed = _parse_aware(task.deadline)
        if parsed is None:
            return ChangeSet(
                **base,
                status="needs_input",
                prompt="공지의 마감 날짜를 다시 확인해야 해요.",
            )
        operations.append(TodoCreateOperation(
            id=f"create_{index}",
            title=(request.inputs.requested_title if len(tasks) == 1 and request.inputs.requested_title else task.title),
            subject=task.course_name,
            original_date=parsed.date().isoformat(),
            deadline=Deadline(
                value=task.deadline,
                source="academic_notice",
                evidence_ref=task.notice_ref,
            ),
        ))
    return ChangeSet(
        **base,
        status="awaiting_approval",
        operations=operations,
        summary=f"공지에서 Todo {len(operations)}개 생성",
    )


def _resolve_candidate(query: str | None, context: WorkflowContext) -> Candidate | list[Candidate] | None:
    if not query:
        return None
    normalized = query.strip().casefold()
    token_match = [item for item in context.candidates if item.selection_token == query]
    if token_match:
        return token_match[0]
    exact = [item for item in context.candidates if item.title.casefold() == normalized]
    matches = exact or [
        item for item in context.candidates
        if normalized in item.title.casefold()
    ]
    if len(matches) == 1:
        return matches[0]
    return matches or None


def _selection_change_set(base: dict, candidates: list[Candidate]) -> ChangeSet:
    return ChangeSet(
        **base,
        status="needs_input",
        candidate_refs=[item.selection_token for item in candidates],
        prompt="대상이 여러 개예요. 변경할 Todo를 선택해 주세요.",
    )


def _local_datetime(
    date_value: str | None,
    time_value: str | None,
    timezone_name: str,
    reference_now: datetime,
) -> datetime | None:
    if not date_value or not time_value:
        return None
    try:
        zone = ZoneInfo(timezone_name)
        resolved_date = _resolve_date(date_value, reference_now.astimezone(zone).date())
        parsed_time = datetime.strptime(time_value, "%H:%M").time()
        return datetime.combine(resolved_date, parsed_time, tzinfo=zone)
    except (ValueError, ZoneInfoNotFoundError):
        return None


def _resolve_date(value: str, today: date) -> date:
    normalized = "".join(value.strip().split())
    if normalized in {"오늘", "today"}:
        return today
    if normalized in {"내일", "tomorrow"}:
        return today + timedelta(days=1)
    if normalized == "모레":
        return today + timedelta(days=2)
    weekdays = {
        "월요일": 0,
        "화요일": 1,
        "수요일": 2,
        "목요일": 3,
        "금요일": 4,
        "토요일": 5,
        "일요일": 6,
    }
    for label, weekday in weekdays.items():
        if not normalized.endswith(label):
            continue
        prefix = normalized[:-len(label)]
        if prefix == "이번주":
            monday = today - timedelta(days=today.weekday())
            return monday + timedelta(days=weekday)
        if prefix == "다음주":
            monday = today - timedelta(days=today.weekday()) + timedelta(days=7)
            return monday + timedelta(days=weekday)
        if not prefix:
            return today + timedelta(days=(weekday - today.weekday()) % 7)
        break
    return date.fromisoformat(value)


def _parse_aware(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _is_half_hour(value: datetime) -> bool:
    return value.minute in {0, 30} and value.second == 0 and value.microsecond == 0


def _candidate_duration(candidate: Candidate) -> int | None:
    if not candidate.planned_start or not candidate.planned_end:
        return None
    start = _parse_aware(candidate.planned_start)
    end = _parse_aware(candidate.planned_end)
    if start is None or end is None or end <= start:
        return None
    return int((end - start).total_seconds() // 60)


def change_set_digest(change_set: ChangeSet) -> str:
    payload = {
        "id": change_set.id,
        "request_id": change_set.request_id,
        "request_revision": change_set.request_revision,
        "revision": change_set.revision,
        "operations": [operation.model_dump(mode="json") for operation in change_set.operations],
        "preconditions": [item.model_dump(mode="json") for item in change_set.preconditions],
        "defaults": [item.model_dump(mode="json") for item in change_set.defaults],
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def candidate_fingerprint(candidate: Candidate) -> str:
    payload = {
        "title": candidate.title,
        "due_date": candidate.due_date,
        "placement_date": candidate.placement_date,
        "course_name": candidate.course_name,
        "planned_start": candidate.planned_start,
        "planned_end": candidate.planned_end,
        "completed": candidate.completed,
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _candidate_preconditions(
    change_set: ChangeSet,
    context: WorkflowContext,
) -> list[CandidatePrecondition]:
    by_ref = {item.selection_token: item for item in context.candidates}
    refs: list[str] = []
    for operation in change_set.operations:
        target = getattr(operation, "target", None)
        if isinstance(target, CandidateTarget) and target.candidate_ref not in refs:
            refs.append(target.candidate_ref)
    return [
        CandidatePrecondition(
            candidate_ref=ref,
            fingerprint=candidate_fingerprint(by_ref[ref]),
        )
        for ref in refs
        if ref in by_ref
    ]


__all__ = [
    "ChangeSet",
    "ExtractionResult",
    "NoticeExtractionOutput",
    "ValidationResult",
    "extract_notice_tasks",
    "prepare_changes",
    "validate_changes",
    "candidate_fingerprint",
    "change_set_digest",
    "SchedulePlaceOperation",
]
