from fastapi.testclient import TestClient

from serinder_agent.config import Settings
from serinder_agent.main import create_app
from serinder_agent.models import AgentIntent, IntentPlan


class Backend:
    async def get_notice_list(self, cookie):
        return {"notices": []}


class Router:
    async def plan(self, question):
        return IntentPlan(intent=AgentIntent.NOTICE_LIST, tool_candidates=["academic_list"])


def test_agent_response_uses_camel_case_resume_fields():
    client = TestClient(create_app(
        Backend(),
        settings=Settings(openai_api_key=None),
        router=Router(),
    ))

    response = client.post(
        "/v1/agent/query",
        json={"question": "공지 보여줘", "threadId": "alias-thread"},
        headers={"Cookie": "JSESSIONID=abc"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["threadId"] == "alias-thread"
    assert "thread_id" not in payload
