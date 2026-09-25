from __future__ import annotations

from datetime import datetime

import pytest

from serinder_agent.backend_client import BackendError
from serinder_agent.v4.backend_adapter import AdapterResult
from serinder_agent.v4.reads import (
    AcademicReadQuery,
    PlannerReadQuery,
    Provenance,
    normalize_todo,
    read_academic,
    read_planner,
)


SEOUL = "+09:00"


def calendar_item(
    *,
    item_id: str,
    title: str,
    item_type: str = "PERSONAL_TODO",
    starts_at: str = "2026-09-22T01:00:00Z",
    original_starts_at: str | None = None,
    ends_at: str | None = None,
    all_day: bool = False,
    completed: bool = False,
    scheduled_date: str | None = "2026-09-22",
    in_library: bool = False,
    planned_start_at: str | None = None,
    planned_end_at: str | None = None,
) -> dict:
    """Backend CalendarItemResponse의 공개 필드를 빠짐없이 재현한다."""

    return {
        "type": item_type,
        "id": item_id,
        "title": title,
        "startsAt": starts_at,
        "originalStartsAt": original_starts_at or starts_at,
        "endsAt": ends_at,
        "allDay": all_day,
        "completed": completed,
        "completedAt": "2026-09-21T04:00:00Z" if completed else None,
        "color": "#2563EB",
        "courseId": None,
        "courseName": "미분류•기타",
        "important": False,
        "folderId": None,
        "folderName": None,
        "displayOrder": 0,
        "displayOrderByDate": {scheduled_date: 0} if scheduled_date else {},
        "scheduledDate": scheduled_date,
        "inLibrary": in_library,
        "userModified": planned_start_at is not None,
        "plannedStartAt": planned_start_at,
        "plannedEndAt": planned_end_at,
    }


class PlannerClient:
    def __init__(self, data: dict, *, physical_reads: int = 2):
        self.data = data
        self.physical_reads = physical_reads

    async def get_planner_items(self, _planner_range, **_kwargs):
        return AdapterResult(data=self.data, physical_reads=self.physical_reads)


class FailingPlannerClient:
    async def get_planner_items(self, _planner_range, **_kwargs):
        raise BackendError("BACKEND_ERROR", "failed", 500)


class AcademicClient:
    async def list_notices(self, **_kwargs):
        return AdapterResult(data={
            "notices": [{
                "id": "notice-1",
                "title": "자료구조 과제 안내",
                "body": "제출 마감은 9월 25일입니다.",
                "courseId": "course-1",
                "courseName": "자료구조",
                "author": "교수",
                "publishedAt": "2026-09-20T00:00:00Z",
                "externalId": "external-1",
                "sourceUrl": None,
            }],
            "lastSyncedAt": "2026-09-21T01:00:00Z",
        }, physical_reads=1)


@pytest.fixture
def week_query() -> PlannerReadQuery:
    return PlannerReadQuery(
        mode="todos",
        start=datetime.fromisoformat(f"2026-09-21T00:00:00{SEOUL}"),
        end=datetime.fromisoformat(f"2026-09-28T00:00:00{SEOUL}"),
        completion_filter="incomplete_only",
        title_query=None,
        include_undated=True,
    )


@pytest.fixture
def client_with_week_todos() -> PlannerClient:
    return PlannerClient({
        "scheduled": [
            calendar_item(item_id="todo-1", title="자료구조 복습"),
            calendar_item(
                item_id="todo-2",
                title="미팅",
                starts_at="2026-09-23T01:00:00Z",
                scheduled_date="2026-09-23",
            ),
        ],
        "library": [],
        "from": "2026-09-20T15:00:00Z",
        "to": "2026-09-27T15:00:00Z",
    })


@pytest.fixture
def library_raw() -> dict:
    return calendar_item(
        item_id="library-1",
        title="언젠가 읽기",
        starts_at="2026-09-20T15:00:00Z",
        scheduled_date=None,
        in_library=True,
    )


@pytest.mark.asyncio
async def test_generic_todo_word_is_not_title_filter(client_with_week_todos, week_query):
    result = await read_planner(week_query, client_with_week_todos)

    assert result.status == "success"
    assert {item.title for item in result.items} == {"자료구조 복습", "미팅"}
    assert week_query.title_query is None


@pytest.mark.asyncio
async def test_todo_read_includes_incomplete_imported_events(week_query):
    client = PlannerClient({
        "scheduled": [
            calendar_item(item_id="todo-1", title="자료구조 복습"),
            calendar_item(
                item_id="event-1",
                title="현대예술의이해 4주차 : Progress start",
                item_type="IMPORTED_EVENT",
                completed=False,
            ),
        ],
        "library": [],
    })

    result = await read_planner(week_query, client)

    assert {item.title for item in result.items} == {
        "자료구조 복습",
        "현대예술의이해 4주차 : Progress start",
    }


@pytest.mark.asyncio
async def test_todo_read_uses_effective_start_for_moved_imported_event(week_query):
    client = PlannerClient({
        "scheduled": [
            calendar_item(
                item_id="event-1",
                title="옮긴 eCampus 일정",
                item_type="IMPORTED_EVENT",
                starts_at="2026-09-24T01:00:00Z",
                original_starts_at="2026-10-10T01:00:00Z",
                scheduled_date="2026-09-24",
            ),
        ],
        "library": [],
    })

    result = await read_planner(week_query, client)

    assert [item.title for item in result.items] == ["옮긴 eCampus 일정"]


@pytest.mark.asyncio
async def test_course_scoped_todo_read_filters_imported_library_items(week_query):
    query = week_query.model_copy(update={"course_ids": ["course-1"]})
    included = calendar_item(
        item_id="event-1",
        title="알고리즘 과제",
        item_type="IMPORTED_EVENT",
        scheduled_date=None,
        in_library=True,
    )
    included["courseId"] = "course-1"
    excluded = calendar_item(
        item_id="event-2",
        title="운영체제 과제",
        item_type="IMPORTED_EVENT",
        scheduled_date=None,
        in_library=True,
    )
    excluded["courseId"] = "course-2"
    personal = calendar_item(
        item_id="todo-1",
        title="개인 장보기",
        scheduled_date=None,
        in_library=True,
    )
    client = PlannerClient({
        "scheduled": [],
        "library": [included, excluded, personal],
    })

    result = await read_planner(query, client)

    assert [item.title for item in result.items] == ["알고리즘 과제", "개인 장보기"]


def test_library_fallback_is_not_known_deadline(library_raw):
    fact = normalize_todo(library_raw, provenance=None)

    assert fact.deadline_certainty == "unknown"
    assert fact.deadline is None
    assert fact.original_start == "2026-09-20T15:00:00Z"
    assert fact.in_library is True


def test_explicit_deadline_provenance_marks_deadline_known(library_raw):
    fact = normalize_todo(
        library_raw,
        provenance=Provenance(
            source_kind="user",
            source_id="request-1",
            semantic="deadline",
            value="2026-09-25T23:00:00+09:00",
        ),
    )

    assert fact.deadline_certainty == "known"
    assert fact.deadline == "2026-09-25T23:00:00+09:00"


@pytest.mark.asyncio
async def test_failed_planner_read_is_not_empty_success(week_query):
    result = await read_planner(week_query, FailingPlannerClient())

    assert result.status == "failed"
    assert result.items == []
    assert result.error_code == "BACKEND_ERROR"
    assert result.coverage.complete is False


@pytest.mark.asyncio
async def test_duplicate_todo_prefers_scheduled_copy(week_query):
    scheduled = calendar_item(
        item_id="same",
        title="중복 Todo",
        planned_start_at="2026-09-23T05:00:00Z",
        planned_end_at="2026-09-23T06:00:00Z",
    )
    library = calendar_item(
        item_id="same",
        title="중복 Todo",
        scheduled_date=None,
        in_library=True,
    )
    client = PlannerClient({"scheduled": [scheduled], "library": [library]})

    result = await read_planner(week_query, client)

    assert len(result.items) == 1
    assert result.items[0].planned_start == "2026-09-23T05:00:00Z"
    assert result.items[0].in_library is False


@pytest.mark.asyncio
async def test_completed_todos_are_excluded(week_query):
    client = PlannerClient({
        "scheduled": [
            calendar_item(item_id="open", title="미완료"),
            calendar_item(item_id="done", title="완료", completed=True),
        ],
        "library": [],
    })

    result = await read_planner(week_query, client)

    assert [item.id for item in result.items] == ["open"]


@pytest.mark.asyncio
async def test_planned_time_in_range_keeps_original_time_outside_range(week_query):
    client = PlannerClient({
        "scheduled": [calendar_item(
            item_id="moved",
            title="옮긴 Todo",
            starts_at="2026-09-23T05:00:00Z",
            original_starts_at="2026-10-10T01:00:00Z",
            planned_start_at="2026-09-23T05:00:00Z",
            planned_end_at="2026-09-23T06:00:00Z",
        )],
        "library": [],
    })

    result = await read_planner(week_query, client)

    assert [item.id for item in result.items] == ["moved"]
    assert result.items[0].original_start == "2026-10-10T01:00:00Z"
    assert result.items[0].planned_start == "2026-09-23T05:00:00Z"


@pytest.mark.asyncio
async def test_explicit_title_filter_is_applied(week_query, client_with_week_todos):
    filtered = week_query.model_copy(update={"title_query": "자료구조"})

    result = await read_planner(filtered, client_with_week_todos)

    assert [item.title for item in result.items] == ["자료구조 복습"]


@pytest.mark.asyncio
async def test_logical_and_physical_reads_are_counted_separately(
    week_query, client_with_week_todos,
):
    result = await read_planner(week_query, client_with_week_todos)

    assert result.coverage.logical_reads == 1
    assert result.coverage.physical_reads == 2
    assert set(result.coverage.collections) == {"scheduled", "library"}


@pytest.mark.asyncio
async def test_academic_list_returns_typed_notice_and_coverage():
    query = AcademicReadQuery(operation="list", period_start=None, period_end=None)

    result = await read_academic(query, AcademicClient())

    assert result.status == "success"
    assert len(result.items) == 1
    assert result.items[0].title == "자료구조 과제 안내"
    assert result.items[0].fact_kind == "notice"
    assert result.coverage.logical_reads == 1
    assert result.coverage.physical_reads == 1
