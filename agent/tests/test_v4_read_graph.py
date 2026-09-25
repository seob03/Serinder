from __future__ import annotations

from datetime import datetime

import pytest

from serinder_agent.backend_client import BackendError
from serinder_agent.v4.backend_adapter import AdapterResult
from serinder_agent.v4.graph import build_graph_v4
from serinder_agent.v4.models import (
    ListNoticesInputs,
    ListNoticesRequest,
    ListScheduleInputs,
    ListScheduleRequest,
    ListTodosInputs,
    ListTodosRequest,
)
from serinder_agent.v4.presenter import present
from serinder_agent.v4.reads import ReadCoverage, ReadResult, TodoFact
from serinder_agent.v4.workflows import Candidate, GatherOutcome, WorkflowContext, gather


NOW = datetime.fromisoformat("2026-09-21T12:00:00+09:00")


def todo_raw(*, item_id: str = "private-id", title: str = "자료구조 복습") -> dict:
    return {
        "type": "PERSONAL_TODO",
        "id": item_id,
        "title": title,
        "startsAt": "2026-09-22T01:00:00Z",
        "originalStartsAt": "2026-09-22T01:00:00Z",
        "endsAt": None,
        "allDay": False,
        "completed": False,
        "completedAt": None,
        "color": "#2563EB",
        "courseId": None,
        "courseName": "미분류•기타",
        "important": False,
        "folderId": "private-folder",
        "folderName": None,
        "displayOrder": 17,
        "displayOrderByDate": {"2026-09-22": 17},
        "scheduledDate": "2026-09-22",
        "inLibrary": False,
        "userModified": False,
        "plannedStartAt": None,
        "plannedEndAt": None,
    }


class PlannerClient:
    def __init__(self, *, items: list[dict] | None = None):
        self.items = items or []
        self.calls: list[tuple] = []

    async def get_planner_items(self, planner_range, **kwargs):
        self.calls.append((planner_range, kwargs))
        return AdapterResult(
            data={"scheduled": self.items, "library": []},
            physical_reads=2,
        )


class FailedPlannerClient:
    async def get_planner_items(self, _planner_range, **_kwargs):
        raise BackendError("BACKEND_ERROR", "failed", 500)


class AcademicClient:
    def __init__(self):
        self.notice_calls = 0

    async def list_notices(self):
        self.notice_calls += 1
        return AdapterResult(
            data={
                "notices": [{
                    "id": "notice-private-id",
                    "title": "자료구조 과제 안내",
                    "body": "본문",
                    "courseId": "course-private-id",
                    "courseName": "자료구조",
                    "author": "교수",
                    "publishedAt": "2026-09-20T00:00:00Z",
                    "externalId": "external-private-id",
                    "sourceUrl": None,
                }],
            },
            physical_reads=1,
        )


@pytest.fixture
def context() -> WorkflowContext:
    return WorkflowContext(reference_now=NOW, timezone="Asia/Seoul")


@pytest.fixture
def todo_request() -> ListTodosRequest:
    return ListTodosRequest(
        kind="list_todos",
        status="ready",
        reference_now=NOW,
        inputs=ListTodosInputs(period="이번 주"),
    )


@pytest.fixture
def failed_read_result() -> ReadResult:
    return ReadResult(
        status="failed",
        items=[],
        error_code="BACKEND_ERROR",
        coverage=ReadCoverage(
            complete=False,
            collections=["scheduled", "library"],
            logical_reads=1,
            physical_reads=0,
        ),
    )


def test_failed_read_never_renders_empty_success(failed_read_result):
    response = present(failed_read_result)

    assert response.status == "failed"
    assert "0개" not in response.message
    assert response.sections == []


def test_successful_empty_read_is_a_normal_empty_result():
    result = ReadResult(
        status="success",
        items=[],
        coverage=ReadCoverage(
            complete=True,
            collections=["scheduled", "library"],
            logical_reads=1,
            physical_reads=2,
        ),
    )

    response = present(result)

    assert response.status == "success"
    assert "없어요" in response.message
    assert response.sections == []


def test_presenter_whitelists_fields_and_drops_backend_ids():
    result = ReadResult(
        status="success",
        items=[TodoFact(
            id="private-id",
            type="PERSONAL_TODO",
            title="자료구조 복습",
            original_start="2026-09-22T01:00:00Z",
            course_name="미분류•기타",
        )],
        coverage=ReadCoverage(
            complete=True,
            collections=["scheduled", "library"],
            logical_reads=1,
            physical_reads=2,
        ),
    )

    payload = present(result).model_dump(mode="json")
    serialized = str(payload)

    assert "private-id" not in serialized
    assert "displayOrder" not in serialized
    assert set(payload) == {"status", "message", "sections", "interaction"}


def test_candidate_selection_exposes_opaque_token_not_backend_id():
    outcome = GatherOutcome(
        status="needs_input",
        workflow_id="update_todo",
        candidates=[Candidate(
            selection_token="candidate-opaque-1",
            backend_id="todo-secret-1",
            title="과제 복습",
            placement_date="2026-09-25",
            course_name="자료구조",
        )],
        prompt="어떤 Todo를 수정할까요?",
    )

    payload = present(outcome).model_dump(mode="json")
    serialized = str(payload)

    assert "candidate-opaque-1" in serialized
    assert "todo-secret-1" not in serialized
    assert payload["interaction"]["kind"] == "choose_candidate"


@pytest.mark.asyncio
async def test_gather_resolves_this_week_without_title_filter(todo_request, context):
    client = PlannerClient(items=[todo_raw()])

    outcome = await gather(todo_request, context, client)

    assert outcome.status == "success"
    assert [item.title for item in outcome.read_result.items] == ["자료구조 복습"]
    planner_range, kwargs = client.calls[0]
    assert planner_range.start.isoformat() == "2026-09-21T00:00:00+09:00"
    assert planner_range.end.isoformat() == "2026-09-28T00:00:00+09:00"
    assert kwargs["course_ids"] is None
    assert outcome.trace.model_calls == 0
    assert outcome.trace.physical_reads == 2


@pytest.mark.asyncio
async def test_simple_read_graph_does_not_call_composer_or_analyzer(todo_request, context):
    class Bomb:
        async def __call__(self, *_args, **_kwargs):
            raise AssertionError("simple read must not invoke a model helper")

    graph = build_graph_v4(
        PlannerClient(items=[todo_raw()]),
        composer=Bomb(),
        analyzer=Bomb(),
    )

    final_state = await graph.ainvoke({"request": todo_request, "context": context})

    assert final_state["response"].status == "success"
    assert final_state["trace"].composer_calls == 0
    assert final_state["trace"].analyzer_calls == 0
    assert final_state["trace"].model_calls == 0
    assert len(final_state["context"].read_results) == 1


@pytest.mark.asyncio
async def test_failed_backend_read_stays_failed_in_graph(todo_request, context):
    graph = build_graph_v4(FailedPlannerClient())

    final_state = await graph.ainvoke({"request": todo_request, "context": context})

    assert final_state["response"].status == "failed"
    assert "0개" not in final_state["response"].message
    assert final_state["response"].sections == []


@pytest.mark.asyncio
async def test_notice_read_uses_only_academic_capability(context):
    request = ListNoticesRequest(
        kind="list_notices",
        status="ready",
        reference_now=NOW,
        inputs=ListNoticesInputs(period=None),
    )
    client = AcademicClient()

    outcome = await gather(request, context, client)

    assert outcome.status == "success"
    assert client.notice_calls == 1
    assert outcome.read_result.items[0].title == "자료구조 과제 안내"
    assert outcome.trace.physical_reads == 1


@pytest.mark.asyncio
async def test_periodless_todo_read_defaults_to_this_week_incomplete_items_and_announces_scope(context):
    completed = {**todo_raw(item_id="done", title="완료 항목"), "completed": True}
    client = PlannerClient(items=[todo_raw(item_id="open", title="미완료 항목"), completed])
    request = ListTodosRequest(
        kind="list_todos",
        status="ready",
        reference_now=NOW,
        inputs=ListTodosInputs(period=None),
    )
    graph = build_graph_v4(client)

    final_state = await graph.ainvoke({"request": request, "context": context})

    response = final_state["response"]
    assert response.message == "이번 주 기준으로 미완료 Todo 1개를 찾았어요."
    assert [item.title for item in response.sections[0].items] == ["미완료 항목"]
    planner_range, kwargs = client.calls[0]
    assert planner_range.start.isoformat() == "2026-09-21T00:00:00+09:00"
    assert planner_range.end.isoformat() == "2026-09-28T00:00:00+09:00"
    assert kwargs["include_completed"] is False


@pytest.mark.asyncio
async def test_unknown_schedule_period_requests_input_without_backend_call(context):
    request = ListScheduleRequest(
        kind="list_schedule",
        status="ready",
        reference_now=NOW,
        inputs=ListScheduleInputs(period="언젠가 적당히"),
    )
    client = PlannerClient(items=[todo_raw()])

    outcome = await gather(request, context, client)

    assert outcome.status == "needs_input"
    assert client.calls == []
    assert "기간" in outcome.prompt
