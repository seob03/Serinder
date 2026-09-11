from fastapi.testclient import TestClient

from serinder_agent.chat_store import ChatStore
from serinder_agent.config import Settings
from serinder_agent.main import create_app
from serinder_agent.router import FallbackQuestionRouter


class ReadBackend:
    async def get_notice_list(self, cookie):
        return {"notices": [], "lastSyncedAt": None}


def test_new_thread_stores_requested_graph_version(tmp_path):
    app = create_app(
        ReadBackend(),
        settings=Settings(openai_api_key=None),
        router=FallbackQuestionRouter(),
        chat_store=ChatStore(tmp_path / "agent.sqlite3"),
    )
    client = TestClient(app)
    headers = {"Cookie": "JSESSIONID=graph-version"}

    response = client.post(
        "/v1/agent/threads",
        json={"title": "동적 계획", "graphVersion": "v2"},
        headers=headers,
    )

    assert response.status_code == 201
    assert response.json()["graphVersion"] == "v2"


def test_v2_thread_query_uses_graph_v2_route(tmp_path, monkeypatch):
    app = create_app(
        ReadBackend(),
        settings=Settings(openai_api_key=None),
        router=FallbackQuestionRouter(),
        chat_store=ChatStore(tmp_path / "agent.sqlite3"),
    )
    client = TestClient(app)
    headers = {"Cookie": "JSESSIONID=graph-version-query"}
    created = client.post(
        "/v1/agent/threads",
        json={"graphVersion": "v2"},
        headers=headers,
    )
    thread_id = created.json()["threadId"]

    response = client.post(
        "/v1/agent/query",
        json={"threadId": thread_id, "question": "공지 목록 보여줘"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["metadata"]["graphVersion"] == "v2"
