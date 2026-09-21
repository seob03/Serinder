"""내부 결과를 사용자 공개 whitelist로 투영한다."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, StrictBool, StrictStr

from .models import StrictModel
from .reads import NoticeFact, ReadResult, SyncStatusFact, TodoFact
from .workflows import GatherOutcome


class PublicItem(StrictModel):
    title: StrictStr
    date: StrictStr | None = None
    date_label: Literal["날짜", "배치일", "게시일"] | None = None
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
    status: Literal["success", "failed", "needs_input", "unsupported"]
    message: StrictStr
    sections: list[PublicSection] = Field(default_factory=list)
    interaction: ChooseCandidateInteraction | MissingInputInteraction | None = None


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
                            date=item.date,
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
        )
    return _present_read(result, workflow_id=None, timezone_name="Asia/Seoul")


def _present_read(
    result: ReadResult,
    *,
    workflow_id: str | None,
    timezone_name: str,
) -> PublicResponse:
    if result.status == "failed":
        return _failed_response()
    if not result.items:
        return PublicResponse(
            status="success",
            message=_empty_message(workflow_id, result),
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
    return PublicResponse(
        status="success",
        message=f"{noun} {len(public_items)}개를 찾았어요.",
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


def _empty_message(workflow_id: str | None, result: ReadResult) -> str:
    if workflow_id == "list_schedule":
        return "해당 기간에 등록된 일정이 없어요."
    if workflow_id in {"list_notices", "search_notices"} or result.coverage.collections == ["notices"]:
        return "조건에 맞는 공지가 없어요."
    return "해당 기간에 등록된 Todo가 없어요."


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


__all__ = ["PublicResponse", "present"]
