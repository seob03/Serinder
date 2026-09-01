import pytest

from serinder_agent.graph import run_agent
from serinder_agent.models import AgentIntent


class FakeBackendClient:
    def __init__(self):
        self.received_cookie = None
        self.calls = []

    async def get_notice_list(self, cookie):
        self.received_cookie = cookie
        self.calls.append("notice")
        return {"notices": [{"id": "notice-1", "title": "TOPCIT"}], "lastSyncedAt": None}

    async def get_planner_items(self, cookie, planner_range, include_completed=True):
        self.received_cookie = cookie
        self.calls.append("planner")
        return {"scheduled": [{"id": "event-1"}], "library": []}


@pytest.mark.asyncio
async def test_graph_routes_notice_question_to_notice_tool():
    backend = FakeBackendClient()

    result = await run_agent("TOPCIT 공지 알려줘", "JSESSIONID=abc", backend)

    assert result.intent is AgentIntent.NOTICE_LIST
    assert result.tool == "get_notice_list"
    assert result.data["notices"]
    assert backend.calls == ["notice"]
    assert backend.received_cookie == "JSESSIONID=abc"


@pytest.mark.asyncio
async def test_graph_uses_injected_llm_router_before_selecting_tool():
    class FakeLLMRouter:
        source = "llm"

        def __init__(self):
            self.question = None

        async def classify(self, question):
            self.question = question
            from serinder_agent.models import RouteDecision

            return RouteDecision(intent=AgentIntent.NOTICE_LIST, source="llm")

    backend = FakeBackendClient()
    router = FakeLLMRouter()

    result = await run_agent(
        "시간표라는 단어가 들어가도 공지만 조회해줘",
        "JSESSIONID=abc",
        backend,
        router=router,
    )

    assert router.question.startswith("시간표")
    assert result.intent is AgentIntent.NOTICE_LIST
    assert backend.calls == ["notice"]


@pytest.mark.asyncio
async def test_graph_routes_planner_question_to_planner_tool():
    backend = FakeBackendClient()

    result = await run_agent("이번 주 시간표와 Todo 보여줘", "JSESSIONID=abc", backend)

    assert result.intent is AgentIntent.PLANNER_LIST
    assert result.tool == "get_planner_items"
    assert result.data["scheduled"]
    assert backend.calls == ["planner"]


@pytest.mark.asyncio
async def test_graph_does_not_call_backend_for_unsupported_question():
    backend = FakeBackendClient()

    result = await run_agent("강릉 날씨 알려줘", "JSESSIONID=abc", backend)

    assert result.intent is AgentIntent.UNSUPPORTED
    assert result.tool is None
    assert backend.calls == []
