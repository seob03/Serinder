from fastapi.testclient import TestClient
import pytest

from serinder_agent.chat_store import ChatStore, owner_key_from_cookie
from serinder_agent.config import Settings
from serinder_agent.main import create_app
from serinder_agent.router import FallbackQuestionRouter
from serinder_agent.models import AgentIntent, AgentResponse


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


@pytest.mark.parametrize("version", ["v1", "v2", "v3"])
def test_thread_version_survives_list_rename_and_reopen(tmp_path, version):
    path = tmp_path / "versions.sqlite3"
    store = ChatStore(path)
    app = create_app(ReadBackend(), Settings(openai_api_key=None), FallbackQuestionRouter(), store)
    client = TestClient(app)
    headers = {"Cookie": "JSESSIONID=versions"}
    created = client.post("/v1/agent/threads", json={"graphVersion": version}, headers=headers)
    assert created.status_code == 201
    thread_id = created.json()["threadId"]
    renamed = client.patch(f"/v1/agent/threads/{thread_id}", json={"title": "이름 변경"}, headers=headers)
    assert renamed.json()["graphVersion"] == version
    assert client.get("/v1/agent/threads", headers=headers).json()[0]["graphVersion"] == version
    store.close()
    reopened = ChatStore(path)
    try:
        assert reopened.get_thread(owner_key_from_cookie(headers["Cookie"]), thread_id).graph_version == version
    finally:
        reopened.close()


@pytest.mark.parametrize("version", ["v1", "v2", "v3"])
def test_dispatch_injects_v3_dependencies_only_for_v3(tmp_path, monkeypatch, version):
    import serinder_agent.graph_versions as versions

    calls = []
    async def run(question, cookie, backend, **kwargs):
        calls.append(kwargs)
        return AgentResponse(intent=AgentIntent.UNSUPPORTED, answer="실행 오류", status="error",
                             threadId=kwargs["thread_id"], metadata={"graphVersion": version})

    def wrong_route(*args, **kwargs):
        pytest.fail("must not switch graph versions or fall back after an error")

    for name in ("run_agent", "run_agent_v2", "run_agent_v3"):
        monkeypatch.setattr(versions, name, wrong_route, raising=False)
    monkeypatch.setattr(versions, {"v1": "run_agent", "v2": "run_agent_v2", "v3": "run_agent_v3"}[version], run)
    planner = object()
    store = ChatStore(tmp_path / "dispatch.sqlite3")
    app = create_app(ReadBackend(), Settings(openai_api_key=None), FallbackQuestionRouter(), store,
                     v3_planner=planner)
    client = TestClient(app)
    headers = {"Cookie": "JSESSIONID=dispatch"}
    created = client.post("/v1/agent/threads", json={"graphVersion": version}, headers=headers)
    assert created.status_code == 201
    thread_id = created.json()["threadId"]
    resume = {"interruptId": "interrupt-1", "fields": {"duration": 30, "title": "과제"}}
    result = client.post("/v1/agent/query", json={"threadId": thread_id, "question": "답변", "resume": resume}, headers=headers)
    assert result.status_code == 200
    assert result.json()["status"] == "error"
    assert len(calls) == 1
    assert calls[0]["resume"] == resume
    assert calls[0]["checkpointer"] is app.state.checkpointer
    if version == "v3":
        assert calls[0]["planner"] is planner
        assert calls[0]["journal"] is store.v3_journal
        assert calls[0]["owner"] == owner_key_from_cookie(headers["Cookie"])
    else:
        assert not {"planner", "journal", "owner"}.intersection(calls[0])
    store.close()


def test_app_creates_default_v3_planner_from_active_settings(tmp_path, monkeypatch):
    import serinder_agent.main as main

    settings = Settings(openai_api_key=None)
    planner = object()
    calls = []
    def factory(active_settings):
        calls.append(active_settings)
        return planner
    monkeypatch.setattr(main, "create_v3_planner", factory, raising=False)
    store = ChatStore(tmp_path / "factory.sqlite3")
    app = create_app(ReadBackend(), settings, FallbackQuestionRouter(), store)
    assert calls == [settings]
    assert app.state.v3_planner is planner
    create_app(ReadBackend(), settings, FallbackQuestionRouter(), store, v3_planner=object())
    assert calls == [settings]
    store.close()


def test_omitted_graph_version_still_defaults_to_v1(tmp_path):
    store = ChatStore(tmp_path / "default.sqlite3")
    client = TestClient(create_app(ReadBackend(), Settings(openai_api_key=None), FallbackQuestionRouter(), store))
    response = client.post("/v1/agent/threads", json={}, headers={"Cookie": "JSESSIONID=default"})
    assert response.json()["graphVersion"] == "v1"
    store.close()
