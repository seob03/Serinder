from fastapi.testclient import TestClient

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
