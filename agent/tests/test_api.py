from fastapi.testclient import TestClient

from serinder_agent.config import Settings
from serinder_agent.main import create_app
from serinder_agent.router import FallbackQuestionRouter


class FakeBackendClient:
    async def get_notice_list(self, cookie):
        return {"notices": [], "lastSyncedAt": None}

    async def get_planner_items(self, cookie, planner_range, include_completed=True):
        return {"scheduled": [], "library": []}


def make_test_client():
    return TestClient(
        create_app(
            FakeBackendClient(),
            settings=Settings(openai_api_key=None),
            router=FallbackQuestionRouter(),
        )
    )


def test_health_endpoint_is_public():
    client = make_test_client()

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_agent_endpoint_requires_browser_cookie():
    client = make_test_client()

    response = client.post("/v1/agent/query", json={"question": "공지 알려줘"})

    assert response.status_code == 401


def test_agent_endpoint_forwards_cookie_to_agent_graph():
    client = make_test_client()

    response = client.post(
        "/v1/agent/query",
        json={"question": "이번 주 시간표 보여줘"},
        headers={"Cookie": "JSESSIONID=abc"},
    )

    assert response.status_code == 200
    assert response.json()["intent"] == "planner_list"


def test_agent_endpoint_allows_the_documented_loopback_frontend_origin():
    client = make_test_client()

    response = client.options(
        "/v1/agent/query",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    assert response.headers["access-control-allow-credentials"] == "true"
