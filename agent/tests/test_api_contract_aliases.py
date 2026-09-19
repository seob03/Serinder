from fastapi.testclient import TestClient

from serinder_agent.config import Settings
from serinder_agent.main import create_app


class Backend:
    async def get_notice_list(self, cookie):
        return {"notices": []}


class Planner:
    async def goals(self, question, **kwargs):
        from serinder_agent.v3.models import GoalPlan
        return GoalPlan(goals=[{"id": "g1", "kind": "read", "description": question}])

    async def next_action(self, context):
        return {"kind": "list_notices", "goal_id": "g1"}


def test_agent_response_uses_camel_case_resume_fields():
    client = TestClient(create_app(
        Backend(),
        settings=Settings(openai_api_key=None),
        v3_planner=Planner(),
    ))

    response = client.post(
        "/agent/query",
        json={"question": "공지 보여줘", "threadId": "alias-thread"},
        headers={"Cookie": "JSESSIONID=abc"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["threadId"] == "alias-thread"
    assert "thread_id" not in payload
