from fastapi.testclient import TestClient

from serinder_agent.chat_store import ChatStore, owner_key_from_cookie
from serinder_agent.config import Settings
from serinder_agent.main import create_app
from serinder_agent.models import AgentIntent, AgentResponse


class ReadBackend:
    async def get_notice_list(self, cookie):
        return {"notices": [], "lastSyncedAt": None}


def test_thread_api_no_longer_exposes_graph_version(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    client = TestClient(
        create_app(
            ReadBackend(),
            settings=Settings(openai_api_key=None),
            chat_store=store,
            v3_planner=object(),
        )
    )

    response = client.post(
        "/agent/threads",
        json={"title": "v3 전용"},
        headers={"Cookie": "JSESSIONID=v3-only-thread"},
    )

    assert response.status_code == 201
    assert "graphVersion" not in response.json()
    columns = {
        row["name"]
        for row in store._connection.execute("PRAGMA table_info(chat_threads)").fetchall()
    }
    assert "graph_version" not in columns
    store.close()


def test_query_always_runs_v3_with_v3_dependencies(tmp_path, monkeypatch):
    import serinder_agent.main as main

    calls = []

    async def run_v3(question, cookie, backend, **kwargs):
        calls.append((question, cookie, backend, kwargs))
        return AgentResponse(
            intent=AgentIntent.UNSUPPORTED,
            answer="v3 실행",
            status="completed",
            threadId=kwargs["thread_id"],
            metadata={},
        )

    monkeypatch.setattr(main, "run_agent_v3", run_v3, raising=False)
    planner = object()
    store = ChatStore(tmp_path / "agent.sqlite3")
    app = create_app(
        ReadBackend(),
        settings=Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=planner,
    )
    client = TestClient(app)
    headers = {"Cookie": "JSESSIONID=v3-only-query"}
    created = client.post("/agent/threads", json={}, headers=headers)
    thread_id = created.json()["threadId"]

    response = client.post(
        "/agent/query",
        json={"threadId": thread_id, "question": "공지 목록 보여줘"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["metadata"]["graphVersion"] == "v3"
    messages = client.get(f"/agent/threads/{thread_id}/messages", headers=headers).json()
    assert messages[-1]["payload"]["metadata"]["graphVersion"] == "v3"
    assert len(calls) == 1
    kwargs = calls[0][3]
    assert kwargs["planner"] is planner
    assert kwargs["journal"] is store.v3_journal
    assert kwargs["owner"] == owner_key_from_cookie(headers["Cookie"])
    assert kwargs["checkpointer"] is app.state.checkpointer
    store.close()
