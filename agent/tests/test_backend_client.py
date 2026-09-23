import json

import httpx
import pytest

from serinder_agent.backend_client import BackendClient, BackendError
from serinder_agent.models import PlannerRange


PLANNER_RANGE = PlannerRange(
    start="2026-09-02T00:00:00+09:00",
    end="2026-09-02T23:59:59.999999+09:00",
)


class RecordingTransport:
    def __init__(self):
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/api/todos/all":
            return httpx.Response(200, json=[{"id": "todo-1", "title": "복습"}], request=request)
        if request.url.path == "/api/ecampus/notices":
            return httpx.Response(
                200,
                json={"notices": [{"id": "notice-1"}], "lastSyncedAt": None},
                request=request,
            )
        if request.url.path == "/api/calendar-items/library":
            return httpx.Response(200, json=[{"id": "todo-1"}], request=request)
        return httpx.Response(200, json=[{"id": "event-1"}], request=request)


@pytest.mark.asyncio
async def test_notice_client_forwards_cookie():
    transport = RecordingTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))

    result = await client.get_notice_list("JSESSIONID=abc")
    await client.aclose()

    assert result["notices"][0]["id"] == "notice-1"
    assert transport.requests[0].headers["cookie"] == "JSESSIONID=abc"


@pytest.mark.asyncio
async def test_planner_client_reads_scheduled_items_and_library():
    transport = RecordingTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))

    result = await client.get_planner_items("JSESSIONID=abc", PLANNER_RANGE)
    await client.aclose()

    assert result["scheduled"] == [{"id": "event-1"}]
    assert result["library"] == [{"id": "todo-1"}]
    assert len(transport.requests) == 2
    assert all(request.headers["cookie"] == "JSESSIONID=abc" for request in transport.requests)
    assert "from=" in str(transport.requests[0].url)
    assert "to=" in str(transport.requests[0].url)


@pytest.mark.asyncio
async def test_client_rejects_missing_cookie_before_network_call():
    transport = RecordingTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))

    with pytest.raises(BackendError) as error:
        await client.get_notice_list("")
    await client.aclose()

    assert error.value.code == "AUTH_REQUIRED"
    assert transport.requests == []


@pytest.mark.asyncio
async def test_client_reads_all_personal_todos_for_target_resolution():
    transport = RecordingTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))

    result = await client.get_todo_candidates("JSESSIONID=abc")
    await client.aclose()

    assert result == {"items": [{"id": "todo-1", "title": "복습"}]}
    assert transport.requests[0].url.path == "/api/todos/all"
    assert transport.requests[0].headers["cookie"] == "JSESSIONID=abc"


class ScheduleMutationTransport:
    def __init__(self):
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, json={"id": "todo-1"}, request=request)


@pytest.mark.asyncio
async def test_resize_uses_existing_start_and_calculates_end_on_schedule_endpoint():
    transport = ScheduleMutationTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))

    await client.mutate_schedule(
        "JSESSIONID=abc",
        "todo-1",
        {
            "operation": "resize",
            "start": "2026-09-08T10:00:00+09:00",
            "duration": 30,
        },
    )
    await client.aclose()

    request = transport.requests[0]
    assert request.url.path == "/api/calendar-items/PERSONAL_TODO/todo-1/schedule"
    assert json.loads(request.content) == {
        "plannedStartAt": "2026-09-08T01:00:00Z",
        "plannedEndAt": "2026-09-08T01:30:00Z",
    }


@pytest.mark.asyncio
async def test_resize_without_start_is_rejected_instead_of_clearing_placement():
    transport = ScheduleMutationTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))

    with pytest.raises(BackendError) as error:
        await client.mutate_schedule(
            "JSESSIONID=abc",
            "todo-1",
            {"operation": "resize", "duration": 30},
        )
    await client.aclose()

    assert error.value.code == "SCHEDULE_START_REQUIRED"
    assert transport.requests == []


@pytest.mark.asyncio
async def test_clear_time_preserves_placement_and_clears_only_planned_fields():
    transport = ScheduleMutationTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))

    await client.mutate_schedule(
        "JSESSIONID=abc; XSRF-TOKEN=token",
        "todo-1",
        {"operation": "clear_time"},
    )
    await client.aclose()

    request = transport.requests[0]
    assert request.url.path == "/api/calendar-items/PERSONAL_TODO/todo-1/schedule"
    assert json.loads(request.content) == {
        "plannedStartAt": None,
        "plannedEndAt": None,
    }


@pytest.mark.asyncio
async def test_move_to_library_uses_placement_endpoint():
    transport = ScheduleMutationTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))

    await client.mutate_schedule(
        "JSESSIONID=abc; XSRF-TOKEN=token",
        "todo-1",
        {"operation": "move_to_library"},
    )
    await client.aclose()

    request = transport.requests[0]
    assert request.url.path == "/api/calendar-items/PERSONAL_TODO/todo-1/placement"
    assert json.loads(request.content)["scheduledDate"] is None


@pytest.mark.asyncio
async def test_date_only_move_uses_placement_endpoint_without_start():
    transport = ScheduleMutationTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))

    await client.mutate_schedule(
        "JSESSIONID=abc; XSRF-TOKEN=token",
        "todo-1",
        {"operation": "move", "date": "2026-09-25"},
    )
    await client.aclose()

    request = transport.requests[0]
    assert request.url.path == "/api/calendar-items/PERSONAL_TODO/todo-1/placement"
    assert json.loads(request.content) == {
        "scheduledDate": "2026-09-25",
        "folderId": None,
        "displayOrder": 0,
    }
