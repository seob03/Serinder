from __future__ import annotations

from datetime import datetime

import pytest

from serinder_agent.v4.changes import (
    NoticeExtractionOutput,
    extract_notice_tasks,
    prepare_changes,
    validate_changes,
)
from serinder_agent.v4.models import (
    CreateTodoRequest,
    CreateTodosFromNoticesRequest,
    MoveScheduleRequest,
    ScheduledTiming,
    UpdateTodoRequest,
)
from serinder_agent.v4.reads import NoticeFact
from serinder_agent.v4.workflows import Candidate, NoticeTaskEvidence, WorkflowContext


NOW = datetime.fromisoformat("2026-09-21T12:00:00+09:00")


@pytest.fixture
def empty_context() -> WorkflowContext:
    return WorkflowContext(reference_now=NOW, timezone="Asia/Seoul")


@pytest.fixture
def scheduled_request() -> CreateTodoRequest:
    return CreateTodoRequest(
        request_id="request-meeting",
        revision=1,
        status="ready",
        kind="create_todo",
        reference_now=NOW,
        inputs={
            "title": "미팅",
            "timing": {
                "kind": "scheduled",
                "date": "2026-09-22",
                "start": "10:00",
                "duration_minutes": None,
            },
        },
    )


def test_new_meeting_has_one_changeset_and_two_operations(
    scheduled_request, empty_context,
):
    changes = prepare_changes(scheduled_request, empty_context)

    assert [op.kind for op in changes.operations] == ["todo_create", "schedule_set"]
    assert changes.operations[1].target.operation_result == changes.operations[0].id
    assert changes.status == "awaiting_approval"


def test_scheduled_creation_records_default_duration_and_one_user_summary(
    scheduled_request, empty_context,
):
    changes = prepare_changes(scheduled_request, empty_context)

    assert changes.operations[1].start == "2026-09-22T10:00:00+09:00"
    assert changes.operations[1].end == "2026-09-22T11:00:00+09:00"
    assert [(item.field, item.value) for item in changes.defaults] == [
        ("duration_minutes", 60),
    ]
    assert changes.summary == "미팅 · 2026-09-22 10:00–11:00 · 기본 1시간"
    assert changes.approval_digest


def test_deadline_is_preserved_without_creating_schedule(empty_context):
    request = CreateTodoRequest.model_validate({
        "request_id": "deadline",
        "revision": 1,
        "status": "ready",
        "kind": "create_todo",
        "reference_now": NOW,
        "inputs": {
            "title": "과제 제출",
            "timing": {"kind": "dated", "date": "2026-09-25"},
            "deadline": {
                "value": "2026-09-25T23:00:00+09:00",
                "source": "user",
            },
        },
    })

    changes = prepare_changes(request, empty_context)

    assert [op.kind for op in changes.operations] == ["todo_create"]
    assert changes.operations[0].deadline.value == "2026-09-25T23:00:00+09:00"


def test_quarter_hour_is_not_silently_rounded(empty_context):
    request = CreateTodoRequest(
        request_id="quarter-hour",
        status="ready",
        kind="create_todo",
        reference_now=NOW,
        inputs={
            "title": "미팅",
            "timing": ScheduledTiming(
                kind="scheduled",
                date="2026-09-22",
                start="10:15",
                duration_minutes=60,
            ),
        },
    )

    changes = prepare_changes(request, empty_context)

    assert changes.status == "needs_input"
    assert changes.operations == []
    assert "30분 단위" in changes.prompt
    assert "10:00" not in changes.summary


def test_existing_todo_update_uses_registered_candidate_reference(empty_context):
    context = empty_context.model_copy(update={
        "candidates": [Candidate(
            selection_token="candidate-1",
            backend_id="private-todo-id",
            title="과제 복습",
            placement_date="2026-09-23",
            course_name="자료구조",
        )],
    })
    request = UpdateTodoRequest(
        request_id="update-1",
        status="ready",
        kind="update_todo",
        reference_now=NOW,
        inputs={
            "target_query": "과제 복습",
            "date": "2026-09-25",
            "date_role": "deadline",
        },
    )

    changes = prepare_changes(request, context)

    assert changes.status == "awaiting_approval"
    assert changes.operations[0].kind == "todo_update"
    assert changes.operations[0].target.candidate_ref == "candidate-1"
    assert "private-todo-id" not in changes.model_dump_json()


def test_update_resolves_relative_weekday_before_backend_operation(empty_context):
    context = empty_context.model_copy(update={
        "candidates": [Candidate(
            selection_token="candidate-1",
            backend_id="private-todo-id",
            title="과제 복습",
            placement_date="2026-09-23",
        )],
    })
    request = UpdateTodoRequest(
        request_id="update-relative-date",
        status="ready",
        kind="update_todo",
        reference_now=NOW,
        inputs={
            "target_query": "과제 복습",
            "date": "이번 주 금요일",
            "date_role": "deadline",
        },
    )

    changes = prepare_changes(request, context)

    assert changes.status == "awaiting_approval"
    assert changes.operations[0].due_date == "2026-09-25"


def test_title_update_and_timetable_move_are_separate_operations(empty_context):
    context = empty_context.model_copy(update={
        "candidates": [Candidate(
            selection_token="candidate-1",
            backend_id="private-todo-id",
            title="장보기",
            due_date="2026-09-23",
            placement_date=None,
        )],
    })
    request = UpdateTodoRequest(
        request_id="update-title-and-placement",
        status="ready",
        kind="update_todo",
        reference_now=NOW,
        inputs={
            "target_query": "장보기",
            "title": "주말 장보기",
            "date": "이번 주 금요일",
            "date_role": "placement",
        },
    )

    changes = prepare_changes(request, context)

    assert changes.status == "awaiting_approval"
    assert [operation.kind for operation in changes.operations] == [
        "todo_update",
        "schedule_place",
    ]
    assert changes.operations[0].title == "주말 장보기"
    assert changes.operations[0].due_date is None
    assert changes.operations[1].date == "2026-09-25"


def test_date_only_schedule_move_does_not_require_a_start_time(empty_context):
    context = empty_context.model_copy(update={
        "candidates": [Candidate(
            selection_token="candidate-1",
            backend_id="private-todo-id",
            title="장보기",
            due_date="2026-09-23",
            placement_date=None,
        )],
    })
    request = MoveScheduleRequest(
        request_id="move-date-only",
        status="ready",
        kind="move_schedule",
        reference_now=NOW,
        inputs={
            "target_query": "장보기",
            "date": "이번 주 금요일",
            "start": None,
        },
    )

    changes = prepare_changes(request, context)

    assert changes.status == "awaiting_approval"
    assert [operation.kind for operation in changes.operations] == ["schedule_place"]
    assert changes.operations[0].date == "2026-09-25"


def test_tied_titles_require_user_selection(empty_context):
    context = empty_context.model_copy(update={
        "candidates": [
            Candidate(
                selection_token="candidate-1",
                backend_id="id-1",
                title="과제 복습",
                placement_date="2026-09-23",
                course_name="자료구조",
            ),
            Candidate(
                selection_token="candidate-2",
                backend_id="id-2",
                title="과제 복습",
                placement_date="2026-09-24",
                course_name="운영체제",
            ),
        ],
    })
    request = UpdateTodoRequest(
        request_id="update-tie",
        status="ready",
        kind="update_todo",
        reference_now=NOW,
        inputs={"target_query": "과제 복습", "completed": True},
    )

    changes = prepare_changes(request, context)

    assert changes.status == "needs_input"
    assert changes.operations == []
    assert changes.candidate_refs == ["candidate-1", "candidate-2"]


def test_validation_rejects_unregistered_candidate_reference(empty_context):
    context = empty_context.model_copy(update={
        "candidates": [Candidate(
            selection_token="candidate-1",
            backend_id="id-1",
            title="과제 복습",
        )],
    })
    request = UpdateTodoRequest(
        request_id="update-valid",
        status="ready",
        kind="update_todo",
        reference_now=NOW,
        inputs={"target_query": "과제 복습", "completed": True},
    )
    changes = prepare_changes(request, context)
    tampered = changes.model_copy(deep=True)
    tampered.operations[0].target.candidate_ref = "invented-candidate"

    validation = validate_changes(tampered, context)

    assert validation.status == "invalid"
    assert "unknown_candidate_ref" in validation.issue_codes


class StubRunnable:
    def __init__(self, output):
        self.output = output

    async def ainvoke(self, _messages):
        return self.output


class StubModel:
    def __init__(self, output):
        self.output = output
        self.schema = None

    def with_structured_output(self, schema, **_kwargs):
        self.schema = schema
        return StubRunnable(self.output)


def notice(body: str = "과제 제출 마감은 2026-09-25 23:00입니다.") -> NoticeFact:
    return NoticeFact(
        id="private-notice-id",
        title="자료구조 과제 안내",
        body=body,
        course_id="private-course-id",
        course_name="자료구조",
        published_at="2026-09-20T00:00:00Z",
    )


def notice_request() -> CreateTodosFromNoticesRequest:
    return CreateTodosFromNoticesRequest(
        request_id="notice-request",
        status="ready",
        kind="create_todos_from_notices",
        reference_now=NOW,
        inputs={"course_query": "자료구조"},
    )


@pytest.mark.asyncio
async def test_notice_extraction_requires_deadline_evidence():
    model = StubModel({
        "candidates": [{
            "notice_ref": "notice:1",
            "title": "자료구조 과제",
            "deadline_text": None,
            "evidence_quote": None,
            "ambiguity": "missing",
        }],
    })

    result = await extract_notice_tasks([notice("과제 안내입니다.")], notice_request(), model)

    assert model.schema is NoticeExtractionOutput
    assert result.status == "needs_input"
    assert "deadline_missing" in result.issue_codes


@pytest.mark.asyncio
async def test_conflicting_notice_deadlines_require_input():
    quote_one = "마감은 2026-09-25 23:00"
    quote_two = "연장 마감은 2026-09-26 23:00"
    model = StubModel({
        "candidates": [
            {
                "notice_ref": "notice:1",
                "title": "자료구조 과제",
                "deadline_text": "2026-09-25T23:00:00+09:00",
                "evidence_quote": quote_one,
                "ambiguity": "ambiguous",
            },
            {
                "notice_ref": "notice:1",
                "title": "자료구조 과제",
                "deadline_text": "2026-09-26T23:00:00+09:00",
                "evidence_quote": quote_two,
                "ambiguity": "ambiguous",
            },
        ],
    })
    source = notice(f"{quote_one}입니다. {quote_two}입니다.")

    result = await extract_notice_tasks([source], notice_request(), model)

    assert result.status == "needs_input"
    assert "deadline_conflict" in result.issue_codes


@pytest.mark.asyncio
async def test_notice_quote_must_exist_in_source():
    model = StubModel({
        "candidates": [{
            "notice_ref": "notice:1",
            "title": "자료구조 과제",
            "deadline_text": "2026-09-25T23:00:00+09:00",
            "evidence_quote": "원문에 없는 문장",
            "ambiguity": "none",
        }],
    })

    result = await extract_notice_tasks([notice()], notice_request(), model)

    assert result.status == "failed"
    assert "evidence_not_found" in result.issue_codes


@pytest.mark.asyncio
async def test_verified_notice_evidence_prepares_todo_changeset(empty_context):
    quote = "마감은 2026-09-25 23:00"
    model = StubModel({
        "candidates": [{
            "notice_ref": "notice:1",
            "title": "자료구조 과제",
            "deadline_text": "2026-09-25T23:00:00+09:00",
            "evidence_quote": quote,
            "ambiguity": "none",
        }],
    })
    extraction = await extract_notice_tasks(
        [notice(f"과제 제출 {quote}입니다.")],
        notice_request(),
        model,
    )
    context = empty_context.model_copy(update={"notice_tasks": extraction.tasks})

    changes = prepare_changes(notice_request(), context)

    assert extraction.status == "success"
    assert changes.status == "awaiting_approval"
    assert [op.kind for op in changes.operations] == ["todo_create"]
    assert changes.operations[0].deadline.source == "academic_notice"
    assert changes.operations[0].deadline.evidence_ref == "notice:1"
