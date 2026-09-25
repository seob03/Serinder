"""내부 결과를 사용자 공개 whitelist로 투영한다."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, StrictBool, StrictStr

from .models import StrictModel
from .interpretation_models import (
    ClarificationNeeded, Interpretation, PartiallySupportedInterpretation,
    UnsupportedInterpretation,
)
from .changes import ChangeSet
from .executor import ExecutionResult
from .reads import NoticeFact, ReadResult, SyncStatusFact, TodoFact
from .workflows import Candidate, GatherOutcome


class PublicItem(StrictModel):
    title: StrictStr
    date: StrictStr | None = None
    date_label: Literal["날짜", "마감일", "배치일", "게시일"] | None = None
    start: StrictStr | None = None
    end: StrictStr | None = None
    completed: StrictBool | None = None
    course_name: StrictStr | None = None


class PublicSection(StrictModel):
    kind: Literal["todos", "schedule", "notices"]
    items: list[PublicItem] = Field(default_factory=list)


class PublicCandidate(StrictModel):
    selection_token: StrictStr
    title: StrictStr
    date: StrictStr | None = None
    course_name: StrictStr | None = None


class ChooseCandidateInteraction(StrictModel):
    kind: Literal["choose_candidate"] = "choose_candidate"
    prompt: StrictStr
    candidates: list[PublicCandidate]


class MissingInputInteraction(StrictModel):
    kind: Literal["provide_input"] = "provide_input"
    prompt: StrictStr
    fields: list[StrictStr] = Field(default_factory=list)


class PublicResponse(StrictModel):
    status: Literal[
        "success",
        "failed",
        "needs_input",
        "unsupported",
        "awaiting_approval",
        "cancelled",
    ]
    message: StrictStr
    sections: list[PublicSection] = Field(default_factory=list)
    interaction: ChooseCandidateInteraction | MissingInputInteraction | None = None


def present_interpretation(interpretation: Interpretation) -> PublicResponse:
    if isinstance(interpretation, ClarificationNeeded):
        return PublicResponse(
            status="needs_input", message=interpretation.question,
            interaction=MissingInputInteraction(
                prompt=interpretation.question, fields=["interpretation_answer"],
            ),
        )
    if isinstance(interpretation, PartiallySupportedInterpretation):
        supported = ", ".join(
            getattr(item.inputs, "title", None)
            or getattr(item.inputs, "target_query", None)
            or item.kind
            for item in interpretation.supported_operations
        )
        unsupported = ", ".join(
            item.request_excerpt for item in interpretation.unsupported_parts
        )
        prompt = f"{supported} 요청은 처리할 수 있지만 {unsupported} 요청은 지원하지 않아요. 가능한 부분만 진행할까요?"
        return PublicResponse(
            status="needs_input", message=prompt,
            interaction=MissingInputInteraction(prompt=prompt, fields=["supported_only"]),
        )
    if isinstance(interpretation, UnsupportedInterpretation):
        return PublicResponse(
            status="unsupported", message="Todo, 시간표, 학사 공지 관련 요청을 도와드릴 수 있어요."
            if interpretation.category == "out_of_scope" else "이 요청은 아직 지원하지 않아요.",
        )
    return PublicResponse(status="unsupported", message="이 요청은 아직 실행할 수 없어요.")


def present(result: ReadResult | GatherOutcome) -> PublicResponse:
    """raw result를 병합하지 않고 허용한 필드만 새 객체로 만든다."""

    if isinstance(result, GatherOutcome):
        if result.status == "needs_input":
            prompt = result.prompt or "정보를 더 알려주세요."
            if result.candidates:
                return PublicResponse(
                    status="needs_input",
                    message=prompt,
                    interaction=ChooseCandidateInteraction(
                        prompt=prompt,
                        candidates=[PublicCandidate(
                            selection_token=item.selection_token,
                            title=item.title,
                            date=item.placement_date or item.due_date,
                            course_name=item.course_name,
                        ) for item in result.candidates],
                    ),
                )
            return PublicResponse(
                status="needs_input",
                message=prompt,
                interaction=MissingInputInteraction(
                    prompt=prompt,
                    fields=result.missing_fields,
                ),
            )
        if result.status == "unsupported":
            return PublicResponse(
                status="unsupported",
                message=result.prompt or "아직 지원하지 않는 요청이에요.",
            )
        if result.read_result is None:
            return _failed_response()
        return _present_read(
            result.read_result,
            workflow_id=result.workflow_id,
            timezone_name=result.timezone,
            period_label=result.period_label,
            completion_filter=result.completion_filter,
        )
    return _present_read(
        result,
        workflow_id=None,
        timezone_name="Asia/Seoul",
        period_label=None,
        completion_filter=None,
    )


def present_change_set(
    change_set: ChangeSet,
    candidates: list[Candidate],
) -> PublicResponse:
    """승인안과 대상 선택 요청을 사용자 공개 정보만으로 표현한다."""

    if change_set.status == "awaiting_approval":
        return PublicResponse(
            status="awaiting_approval",
            message=f"다음 변경을 승인하시겠어요?\n{change_set.summary}",
        )
    if change_set.status == "cancelled":
        return PublicResponse(status="cancelled", message="변경을 취소했어요.")
    if change_set.status == "needs_input":
        prompt = change_set.prompt or "정보를 더 알려주세요."
        by_ref = {candidate.selection_token: candidate for candidate in candidates}
        choices = [by_ref[ref] for ref in change_set.candidate_refs if ref in by_ref]
        if choices:
            return PublicResponse(
                status="needs_input",
                message=prompt,
                interaction=ChooseCandidateInteraction(
                    prompt=prompt,
                    candidates=[PublicCandidate(
                        selection_token=item.selection_token,
                        title=item.title,
                        date=item.placement_date or item.due_date,
                        course_name=item.course_name,
                    ) for item in choices],
                ),
            )
        return PublicResponse(
            status="needs_input",
            message=prompt,
            interaction=MissingInputInteraction(prompt=prompt),
        )
    return PublicResponse(
        status="failed",
        message="변경안을 준비하지 못했어요. 요청을 다시 확인해 주세요.",
    )


def present_execution(
    result: ExecutionResult,
    *,
    request_kind: str,
    timezone_name: str,
) -> PublicResponse:
    """검증된 저장 결과에서 내부 저장 ID를 제거해 응답한다."""

    if result.status != "success":
        error_codes = {
            code for code in [
                result.error_code,
                *(outcome.error_code for outcome in result.outcomes),
            ] if code
        }
        if "AUTH_REQUIRED" in error_codes:
            message = "로그인이 만료됐거나 쓰기 권한을 확인할 수 없어요. 다시 로그인한 뒤 재시도해 주세요."
        elif result.status == "partial":
            verified = _field_labels(
                field
                for outcome in result.outcomes
                for field in outcome.verified_fields
            )
            mismatched = _field_labels(
                field
                for outcome in result.outcomes
                for field in outcome.mismatched_fields
            )
            if verified and mismatched:
                message = (
                    f"{verified}은 저장됐지만 {mismatched}은 확인하지 못했어요. "
                    "저장된 변경은 다시 실행하지 않아요."
                )
            else:
                message = "일부 변경만 저장됐어요. 저장된 작업은 다시 실행하지 않아요."
        elif result.status == "reapproval_required":
            message = "대상 Todo가 바뀌어 다시 확인이 필요해요."
        elif result.status == "unknown":
            message = "저장 여부를 확정하지 못했어요. 같은 변경을 자동으로 다시 보내지 않았어요."
        else:
            message = "변경을 저장하지 못했어요."
        return PublicResponse(status="failed", message=message)

    if request_kind == "delete_todo":
        return PublicResponse(status="success", message="Todo를 삭제했어요.")

    verified_by_ref: dict[str, set[str]] = {}
    for outcome in result.outcomes:
        if outcome.item is not None:
            verified_by_ref.setdefault(outcome.item.saved_ref, set()).update(outcome.verified_fields)

    items = []
    for item in result.items:
        date_value, start = _display_datetime(item.planned_start, timezone_name)
        _, end = _display_datetime(item.planned_end, timezone_name)
        verified_fields = verified_by_ref.get(item.saved_ref, set())
        if "placement_date" in verified_fields:
            shown_date = item.placement_date
            date_label = "배치일"
        elif "due_date" in verified_fields:
            shown_date = item.due_date
            date_label = "마감일"
        else:
            shown_date = item.placement_date or item.due_date or date_value
            date_label = "날짜"
        items.append(PublicItem(
            title=item.title,
            date=shown_date,
            date_label=date_label,
            start=start,
            end=end,
            completed=item.completed,
            course_name=item.course_name,
        ))
    message = (
        "Todo를 만들고 저장 결과도 확인했어요."
        if request_kind == "create_todo"
        else "Todo를 수정하고 저장 결과도 확인했어요."
    )
    return PublicResponse(
        status="success",
        message=message,
        sections=[PublicSection(kind="todos", items=items)] if items else [],
    )


def _present_read(
    result: ReadResult,
    *,
    workflow_id: str | None,
    timezone_name: str,
    period_label: str | None,
    completion_filter: str | None,
) -> PublicResponse:
    if result.status == "failed":
        return _failed_response()
    if not result.items:
        return PublicResponse(
            status="success",
            message=_empty_message(
                workflow_id,
                result,
                period_label=period_label,
                completion_filter=completion_filter,
            ),
        )

    if all(isinstance(item, NoticeFact) for item in result.items):
        items = [_public_notice(item, timezone_name) for item in result.items if isinstance(item, NoticeFact)]
        return PublicResponse(
            status="success",
            message=f"공지 {len(items)}개를 찾았어요.",
            sections=[PublicSection(kind="notices", items=items)],
        )
    if all(isinstance(item, SyncStatusFact) for item in result.items):
        return PublicResponse(status="success", message="공지 동기화 상태를 확인했어요.")

    todos = [item for item in result.items if isinstance(item, TodoFact)]
    is_schedule = workflow_id == "list_schedule"
    public_items = [_public_todo(item, timezone_name, is_schedule) for item in todos]
    noun = "일정" if is_schedule else "Todo"
    prefix = ""
    if not is_schedule:
        scope = f"{period_label} 기준으로 " if period_label else ""
        status = _completion_label(completion_filter)
        prefix = f"{scope}{status}"
    return PublicResponse(
        status="success",
        message=f"{prefix}{noun} {len(public_items)}개를 찾았어요.",
        sections=[PublicSection(
            kind="schedule" if is_schedule else "todos",
            items=public_items,
        )],
    )


def _failed_response() -> PublicResponse:
    return PublicResponse(
        status="failed",
        message="데이터를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.",
        sections=[],
    )


def _empty_message(
    workflow_id: str | None,
    result: ReadResult,
    *,
    period_label: str | None,
    completion_filter: str | None,
) -> str:
    if workflow_id == "list_schedule":
        return "해당 기간에 등록된 일정이 없어요."
    if workflow_id in {"list_notices", "search_notices"} or result.coverage.collections == ["notices"]:
        return "조건에 맞는 공지가 없어요."
    if workflow_id == "list_todos" and period_label:
        return f"{period_label} 기준으로 등록된 {_completion_label(completion_filter)}Todo가 없어요."
    return "해당 기간에 등록된 Todo가 없어요."


def _completion_label(completion_filter: str | None) -> str:
    if completion_filter == "incomplete_only":
        return "미완료 "
    if completion_filter == "completed_only":
        return "완료 "
    return ""


def _public_todo(item: TodoFact, timezone_name: str, schedule: bool) -> PublicItem:
    start_value = item.planned_start or item.original_start
    end_value = item.planned_end
    date_value, start = _display_datetime(start_value, timezone_name)
    _, end = _display_datetime(end_value, timezone_name)
    if not schedule:
        start = None
        end = None
    return PublicItem(
        title=item.title,
        date=item.scheduled_date or date_value,
        date_label="배치일" if schedule else "날짜",
        start=start,
        end=end,
        completed=item.completed,
        course_name=item.course_name,
    )


def _public_notice(item: NoticeFact, timezone_name: str) -> PublicItem:
    published, _ = _display_datetime(item.published_at, timezone_name)
    return PublicItem(
        title=item.title,
        date=published,
        date_label="게시일",
        course_name=item.course_name,
    )


def _display_datetime(value: str | None, timezone_name: str) -> tuple[str | None, str | None]:
    if not value:
        return None, None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(ZoneInfo(timezone_name))
        return parsed.date().isoformat(), parsed.strftime("%H:%M")
    except (ValueError, KeyError):
        return None, None


def _field_labels(fields) -> str:
    labels = {
        "title": "제목",
        "subject": "과목",
        "due_date": "마감일",
        "placement_date": "시간표 배치일",
        "completed": "완료 상태",
        "planned_start": "시작 시간",
        "planned_end": "종료 시간",
        "planned_time": "배치 시간",
        "placement": "시간표 위치",
    }
    unique = list(dict.fromkeys(labels.get(field, field) for field in fields))
    return ", ".join(unique)


__all__ = [
    "PublicResponse",
    "present",
    "present_change_set",
    "present_execution",
]
