import pytest

from serinder_agent.models import PlannerRange
from serinder_agent.tools import create_agent_tools


class FakeBackendClient:
    def __init__(self):
        self.received_cookie = None
        self.received_range = None

    async def get_notice_list(self, cookie):
        self.received_cookie = cookie
        return {"notices": [{"id": "notice-1"}], "lastSyncedAt": None}

    async def get_planner_items(self, cookie, planner_range, include_completed=True):
        self.received_cookie = cookie
        self.received_range = planner_range
        return {"scheduled": [], "library": [], "from": "", "to": ""}

    async def get_todo_candidates(self, cookie):
        self.received_cookie = cookie
        return {
            "items": [
                {
                    "id": "todo-1",
                    "title": "운영체제 과제1",
                    "courseName": "운영체제",
                    "scheduledDate": "2026-09-10",
                    "inLibrary": True,
                }
            ]
        }


@pytest.mark.asyncio
async def test_notice_tool_uses_bound_authenticated_backend_client():
    backend = FakeBackendClient()
    tools = create_agent_tools(backend, "JSESSIONID=abc")

    result = await tools.get_notice_list.ainvoke({})

    assert result["notices"] == [{"id": "notice-1"}]
    assert backend.received_cookie == "JSESSIONID=abc"


@pytest.mark.asyncio
async def test_planner_tool_resolves_question_date_before_calling_backend():
    backend = FakeBackendClient()
    tools = create_agent_tools(backend, "JSESSIONID=abc")

    await tools.get_planner_items.ainvoke({"question": "오늘 일정 보여줘"})

    assert backend.received_cookie == "JSESSIONID=abc"
    assert isinstance(backend.received_range, PlannerRange)


@pytest.mark.asyncio
async def test_todo_resolve_tool_returns_ranked_candidates_from_authenticated_backend():
    backend = FakeBackendClient()
    tools = create_agent_tools(backend, "JSESSIONID=abc")

    result = await tools.todo_resolve.ainvoke({"query": "운영체제 과제"})

    assert result["candidates"][0]["title"] == "운영체제 과제1"
    assert backend.received_cookie == "JSESSIONID=abc"
