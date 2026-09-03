import httpx
import pytest

from serinder_agent.backend_client import BackendClient
from serinder_agent.tools import create_agent_tools


class RecordingMutationTransport:
    def __init__(self):
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "POST" and request.url.path == "/api/todos/library":
            return httpx.Response(
                201,
                json={"type": "PERSONAL_TODO", "id": "todo-1", "title": "복습"},
                request=request,
            )
        if request.method == "PATCH" and request.url.path == "/api/todos/todo-1":
            return httpx.Response(
                200,
                json={"type": "PERSONAL_TODO", "id": "todo-1", "title": "수정된 복습"},
                request=request,
            )
        if request.method == "DELETE" and request.url.path == "/api/todos/todo-1":
            return httpx.Response(204, request=request)
        if request.method == "PATCH" and request.url.path.endswith("/schedule"):
            return httpx.Response(
                200,
                json={"type": "PERSONAL_TODO", "id": "todo-1", "plannedStartAt": "2026-09-08T01:00:00Z"},
                request=request,
            )
        return httpx.Response(404, json={"message": "not found"}, request=request)


@pytest.mark.asyncio
async def test_todo_mutation_tool_uses_library_endpoint_for_unscheduled_create():
    transport = RecordingMutationTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))
    tools = create_agent_tools(client, "JSESSIONID=abc")

    result = await tools.todo_mutation.ainvoke(
        {"operation": "create", "title": "복습", "dueDate": None}
    )
    await client.aclose()

    assert result["id"] == "todo-1"
    assert transport.requests[0].method == "POST"
    assert transport.requests[0].url.path == "/api/todos/library"
    assert transport.requests[0].headers["cookie"] == "JSESSIONID=abc"


@pytest.mark.asyncio
async def test_schedule_mutation_tool_sends_planned_range():
    transport = RecordingMutationTransport()
    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))
    tools = create_agent_tools(client, "JSESSIONID=abc")

    result = await tools.schedule_mutation.ainvoke(
        {
            "operation": "place",
            "todoId": "todo-1",
            "date": "2026-09-08",
            "start": "2026-09-08T10:00:00+09:00",
            "duration": 60,
        }
    )
    await client.aclose()

    assert result["id"] == "todo-1"
    request = transport.requests[0]
    assert request.method == "PATCH"
    assert request.url.path == "/api/calendar-items/PERSONAL_TODO/todo-1/schedule"
    assert request.headers["cookie"] == "JSESSIONID=abc"
