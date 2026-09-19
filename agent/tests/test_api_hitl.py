from fastapi.testclient import TestClient
import pytest

from serinder_agent.chat_store import ChatStore, owner_key_from_cookie
from serinder_agent.config import Settings
from serinder_agent.main import create_app
from serinder_agent.models import AgentIntent, IntentPlan, ToolOperation


class WriteBackend:
    def __init__(self):
        self.writes = []

    async def create_todo(self, cookie, payload):
        self.writes.append((cookie, payload))
        return {"id": "todo-1", **payload}


class CreateRouter:
    async def plan(self, question):
        return IntentPlan(
            intent=AgentIntent.TODO_CREATE,
            tool_candidates=["todo_mutation"],
            operation=ToolOperation.CREATE,
            slots={"title": "복습"},
            source="fallback",
        )


def test_api_resumes_same_human_approval_thread():
    backend = WriteBackend()
    client = TestClient(
        create_app(
            backend,
            settings=Settings(openai_api_key=None),
            router=CreateRouter(),
        )
    )

    pending = client.post(
        "/v1/agent/query",
        json={"question": "복습 Todo 추가해줘", "threadId": "api-thread"},
        headers={"Cookie": "JSESSIONID=abc"},
    )
    assert pending.status_code == 200
    assert pending.json()["status"] == "awaiting_approval"
    assert backend.writes == []

    completed = client.post(
        "/v1/agent/query",
        json={
            "question": "승인",
            "threadId": "api-thread",
            "resume": {"approved": True},
        },
        headers={"Cookie": "JSESSIONID=abc"},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    assert backend.writes[0][1]["title"] == "복습"


class V3CreatePlanner:
    def __init__(self):
        self.goal_calls = 0

    async def goals(self, question, **kwargs):
        from serinder_agent.v3.models import GoalPlan
        self.goal_calls += 1
        return GoalPlan(goals=[{"id": "g1", "kind": "create", "description": question}])

    async def next_action(self, context):
        from serinder_agent.v3.models import parse_action
        return parse_action({"kind": "create_todo", "goal_id": "g1"})


class V3WriteBackend(WriteBackend):
    async def get_todo_candidates(self, cookie):
        return [{"id": "todo-1", "type": "PERSONAL_TODO", **payload} for _, payload in self.writes]


def v3_client(tmp_path):
    backend, planner = V3WriteBackend(), V3CreatePlanner()
    store = ChatStore(tmp_path / "v3-hitl.sqlite3")
    app = create_app(backend, Settings(openai_api_key=None), CreateRouter(), store, v3_planner=planner)
    client = TestClient(app)
    headers = {"Cookie": "JSESSIONID=v3-owner"}
    created = client.post("/v1/agent/threads", json={"graphVersion": "v3"}, headers=headers)
    assert created.status_code == 201
    return client, headers, created.json()["threadId"], backend, planner, store


def v3_query(client, headers, thread_id, resume=None):
    body = {"question": "Todo를 만들어줘" if resume is None else "입력 응답", "threadId": thread_id}
    if resume is not None:
        body["resume"] = resume
    result = client.post("/v1/agent/query", json=body, headers=headers)
    assert result.status_code == 200
    return result.json()


def test_v3_api_round_trip_preserves_interrupts_and_saved_response(tmp_path):
    client, headers, thread_id, backend, planner, store = v3_client(tmp_path)
    fields = v3_query(client, headers, thread_id)
    assert fields["status"] == "needs_input"
    assert fields["metadata"]["pendingKind"] == "fields"
    approval = v3_query(client, headers, thread_id, {
        "interruptId": fields["metadata"]["interruptId"], "fields": {"title": "검증 과제"},
    })
    assert approval["status"] == "awaiting_approval"
    token = approval["metadata"]["interruptId"]
    assert token != fields["metadata"]["interruptId"]
    for stale in ({"approved": True}, {"interruptId": fields["metadata"]["interruptId"], "approved": True}):
        rejected = v3_query(client, headers, thread_id, stale)
        assert rejected["status"] == "awaiting_approval"
        assert rejected["metadata"]["interruptId"] == token
        assert rejected["metadata"]["inputRejected"] is True
        assert backend.writes == []
    completed = v3_query(client, headers, thread_id, {"interruptId": token, "approved": True})
    assert completed["status"] == "completed"
    assert "검증 과제" in completed["answer"]
    assert len(backend.writes) == 1
    assert planner.goal_calls == 1
    assert v3_query(client, headers, thread_id, {"interruptId": token, "approved": True})["status"] == "error"
    assert len(backend.writes) == 1
    messages = client.get(f"/v1/agent/threads/{thread_id}/messages", headers=headers).json()
    assert any(message["payload"] == completed for message in messages if message["role"] == "ai")
    assert client.get("/v1/agent/threads", headers=headers).json()[0]["graphVersion"] == "v3"
    store.close()


def test_v3_api_cross_owner_cannot_read_resume_rename_or_delete(tmp_path):
    client, headers, thread_id, backend, planner, store = v3_client(tmp_path)
    pending = v3_query(client, headers, thread_id)
    other = {"Cookie": "JSESSIONID=other-owner"}
    owner = owner_key_from_cookie(headers["Cookie"])
    store.v3_journal.reserve(owner, thread_id, "run", "write", {})
    assert client.get("/v1/agent/threads", headers=other).json() == []
    assert client.get(f"/v1/agent/threads/{thread_id}/messages", headers=other).status_code == 404
    assert client.patch(f"/v1/agent/threads/{thread_id}", json={"title": "탈취"}, headers=other).status_code == 404
    assert client.delete(f"/v1/agent/threads/{thread_id}", headers=other).status_code == 404
    response = client.post("/v1/agent/query", headers=other, json={"question": "승인", "threadId": thread_id,
        "resume": {"interruptId": pending["metadata"]["interruptId"], "approved": True}})
    assert response.status_code == 404
    assert len(store.list_messages(owner, thread_id)) == 2
    assert store.v3_journal.get(owner, thread_id, "run", "write")
    assert planner.goal_calls == 1
    assert backend.writes == []
    assert client.delete(f"/v1/agent/threads/{thread_id}", headers=headers).status_code == 204
    assert store.v3_journal.get(owner, thread_id, "run", "write") is None
    store.close()


def test_v3_api_restart_expires_resume_without_replanning_or_writes(tmp_path):
    client, headers, thread_id, backend, planner, store = v3_client(tmp_path)
    fields = v3_query(client, headers, thread_id)
    restarted = TestClient(create_app(backend, Settings(openai_api_key=None), CreateRouter(), store, v3_planner=planner))
    response = v3_query(restarted, headers, thread_id, {
        "interruptId": fields["metadata"]["interruptId"], "fields": {"title": "금지"},
    })
    assert response["status"] == "error"
    assert "만료" in response["answer"]
    assert response["metadata"]["graphVersion"] == "v3"
    assert planner.goal_calls == 1
    assert backend.writes == []
    store.close()


@pytest.mark.parametrize("thread_id,expected", [(None, 422), ("missing-thread", 404)])
def test_resume_does_not_create_a_new_default_version_thread(tmp_path, thread_id, expected):
    store = ChatStore(tmp_path / "missing.sqlite3")
    backend = WriteBackend()
    client = TestClient(create_app(backend, Settings(openai_api_key=None), CreateRouter(), store))
    headers = {"Cookie": "JSESSIONID=missing-owner"}
    response = client.post("/v1/agent/query", headers=headers, json={
        "question": "승인", "threadId": thread_id, "resume": {"interruptId": "expired", "approved": True},
    })
    assert response.status_code == expected
    assert client.get("/v1/agent/threads", headers=headers).json() == []
    assert backend.writes == []
    store.close()
