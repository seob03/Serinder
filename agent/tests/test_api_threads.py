from fastapi.testclient import TestClient

from serinder_agent.chat_store import ChatStore
from serinder_agent.config import Settings
from serinder_agent.main import create_app


class ReadBackend:
    async def get_notice_list(self, cookie):
        return {"notices": [], "lastSyncedAt": None}

    async def get_planner_items(self, cookie, planner_range, include_completed=True, **kwargs):
        return {
            "scheduled": [],
            "library": [],
            "from": planner_range.start.isoformat(),
            "to": planner_range.end.isoformat(),
        }


class ReadPlanner:
    async def goals(self, question, **kwargs):
        from serinder_agent.v3.models import GoalPlan
        return GoalPlan(goals=[{"id": "g1", "kind": "read", "description": question}])

    async def next_action(self, context):
        return {"kind": "list_planner", "goal_id": "g1"}


def test_thread_endpoints_keep_messages_isolated_by_login_cookie(tmp_path):
    app = create_app(
        ReadBackend(),
        settings=Settings(openai_api_key=None),
        chat_store=ChatStore(tmp_path / "agent.sqlite3"),
        v3_planner=ReadPlanner(),
    )
    client = TestClient(app)
    headers_a = {"Cookie": "JSESSIONID=user-a"}
    headers_b = {"Cookie": "JSESSIONID=user-b"}

    created = client.post(
        "/agent/threads",
        json={"title": "학업 계획"},
        headers=headers_a,
    )
    assert created.status_code == 201
    thread_id = created.json()["threadId"]

    response = client.post(
        "/agent/query",
        json={"question": "이번 주 시간표 보여줘", "threadId": thread_id},
        headers=headers_a,
    )
    assert response.status_code == 200

    messages = client.get(f"/agent/threads/{thread_id}/messages", headers=headers_a)
    assert messages.status_code == 200
    assert [item["role"] for item in messages.json()] == ["human", "ai"]

    other_rooms = client.get("/agent/threads", headers=headers_b)
    assert other_rooms.status_code == 200
    assert other_rooms.json() == []

    forbidden = client.get(f"/agent/threads/{thread_id}/messages", headers=headers_b)
    assert forbidden.status_code == 404


def test_first_query_uses_the_server_created_thread_id(tmp_path):
    app = create_app(
        ReadBackend(),
        settings=Settings(openai_api_key=None),
        chat_store=ChatStore(tmp_path / "agent.sqlite3"),
        v3_planner=ReadPlanner(),
    )
    client = TestClient(app)
    headers = {"Cookie": "JSESSIONID=first-query"}

    response = client.post(
        "/agent/query",
        json={"question": "이번 주 시간표 보여줘"},
        headers=headers,
    )

    assert response.status_code == 200
    thread_id = response.json()["threadId"]
    rooms = client.get("/agent/threads", headers=headers)
    assert [room["threadId"] for room in rooms.json()] == [thread_id]
    messages = client.get(f"/agent/threads/{thread_id}/messages", headers=headers)
    assert messages.status_code == 200
    assert [item["role"] for item in messages.json()] == ["human", "ai"]
