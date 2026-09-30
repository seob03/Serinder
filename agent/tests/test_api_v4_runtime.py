from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from serinder_agent.chat_store import ChatStore
from serinder_agent.config import Settings
from serinder_agent.main import create_app


REFERENCE_NOW = datetime(2026, 9, 21, 9, 0, tzinfo=ZoneInfo("Asia/Seoul"))


class StubRunnable:
    async def ainvoke(self, _messages):
        return {
            "kind": "list_todos",
            "inputs": {
                "period": "이번 주",
                "completion_filter": "incomplete_only",
                "include_undated": True,
            },
        }


class V4Model:
    def with_structured_output(self, _schema, **_kwargs):
        return StubRunnable()


class V4Backend:
    async def get_planner_items(self, _cookie, _planner_range, **_kwargs):
        return {
            "scheduled": [{
                "type": "PERSONAL_TODO", "id": "todo-1", "title": "자료구조 복습",
                "startsAt": "2026-09-22T01:00:00Z", "originalStartsAt": "2026-09-22T01:00:00Z",
                "endsAt": None, "allDay": False, "completed": False, "courseId": None,
                "courseName": "자료구조", "scheduledDate": "2026-09-22", "inLibrary": False,
                "plannedStartAt": None, "plannedEndAt": None,
            }],
            "library": [],
        }


def test_explicit_v4_engine_runs_v4_and_returns_public_projection(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    app = create_app(
        V4Backend(), Settings(openai_api_key=None), chat_store=store,
        v3_planner=object(), v4_model=V4Model(),
        now_provider=lambda: REFERENCE_NOW,
    )
    client = TestClient(app)

    response = client.post(
        "/agent/query",
        json={"question": "이번 주 Todo 보여줘", "engine": "v4"},
        headers={"Cookie": "JSESSIONID=v4-test"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["metadata"]["graphVersion"] == "v4"
    assert body["answer"] == "이번 주 기준으로 미완료 Todo 1개를 찾았어요."
    serialized = response.text
    assert "자료구조 복습" in serialized
    assert "todo-1" not in serialized
    assert "displayOrder" not in serialized
    store.close()


def test_unknown_engine_is_rejected_by_request_schema(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    client = TestClient(create_app(
        V4Backend(), Settings(openai_api_key=None), chat_store=store,
        v3_planner=object(), v4_model=V4Model(),
    ))

    response = client.post(
        "/agent/query",
        json={"question": "질문", "engine": "v5"},
        headers={"Cookie": "JSESSIONID=v4-test"},
    )

    assert response.status_code == 422
    store.close()
