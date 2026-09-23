from copy import deepcopy

from fastapi.testclient import TestClient

from serinder_agent.chat_store import ChatStore
from serinder_agent.config import Settings
from serinder_agent.main import create_app


class NoBusinessBackend:
    def __init__(self):
        self.calls = 0

    def __getattr__(self, _name):
        self.calls += 1
        raise AssertionError("interpretation result must not call backend")


class SequenceModel:
    def __init__(self, *outputs):
        self.outputs = list(outputs)

    def with_structured_output(self, _schema, **_kwargs):
        return self

    async def ainvoke(self, _messages):
        return deepcopy(self.outputs.pop(0))


def _app(tmp_path, *outputs, backend=None):
    backend = backend or NoBusinessBackend()
    store = ChatStore(tmp_path / "agent.sqlite3")
    app = create_app(
        backend, Settings(openai_api_key=None, v4_interpretation_mode="atomic"),
        chat_store=store, v3_planner=object(), v4_model=SequenceModel(*outputs),
    )
    return TestClient(app), backend, store


def _query(client, question, **extra):
    return client.post("/agent/query", json={"engine": "v4", "question": question, **extra},
                       headers={"Cookie": "JSESSIONID=atomic-test"})


def test_out_of_scope_does_not_touch_backend(tmp_path):
    client, backend, store = _app(tmp_path, {"interpretation": {
        "status": "unsupported", "category": "out_of_scope", "request_excerpt": "갈비탕 메뉴 알려줘",
    }})
    response = _query(client, "갈비탕 메뉴 알려줘")
    assert response.status_code == 200
    assert response.json()["status"] == "error"
    assert backend.calls == 0
    store.close()


def test_two_operations_do_not_partially_read(tmp_path):
    client, backend, store = _app(tmp_path, {"interpretation": {
        "status": "resolved", "operations": [
            {"kind": "list_todos", "inputs": {}},
            {"kind": "list_notices", "inputs": {}},
        ],
    }})
    response = _query(client, "이번 주 Todo와 공지 보여줘")
    assert response.status_code == 200
    assert "한 번" in response.json()["answer"]
    assert backend.calls == 0
    store.close()


def test_parser_failure_does_not_turn_into_unsupported_request(tmp_path):
    malformed = {"interpretation": {"status": "resolved", "operations": []}}
    client, backend, store = _app(tmp_path, malformed, malformed)
    response = _query(client, "질문")
    assert response.status_code == 200
    assert response.json()["metadata"]["executionStatus"] == "PARSER_OUTPUT_INVALID"
    assert backend.calls == 0
    store.close()


def test_ambiguity_is_input_request_without_backend_calls(tmp_path):
    client, backend, store = _app(tmp_path, {"interpretation": {
        "status": "needs_clarification", "reason": "ambiguous_intent", "question": "언제로 옮길까요?",
    }})
    response = _query(client, "컴네 복습 조정해줘")
    assert response.status_code == 200
    assert response.json()["status"] == "needs_input"
    assert response.json()["metadata"]["pendingKind"] == "fields"
    assert backend.calls == 0
    store.close()


def test_atomic_create_then_schedule_in_same_thread_uses_new_question(tmp_path):
    from test_api_v4_mutations import MutationBackend

    backend = MutationBackend()
    client, _, store = _app(tmp_path,
        {"interpretation": {"status": "resolved", "operations": [{
            "kind": "create_todo", "inputs": {"title": "컴네 복습", "timing": {"kind": "unscheduled"}},
        }]}},
        {"interpretation": {"status": "resolved", "operations": [{
            "kind": "set_schedule", "inputs": {
                "target_query": "컴네 복습", "date": "2026-09-24", "start": "10:00",
            },
        }]}}, backend=backend)
    proposed = _query(client, "컴네 복습 Todo 만들어줘").json()
    assert proposed["status"] == "awaiting_approval"
    approved = _query(client, "승인", threadId=proposed["threadId"], resume={
        "interruptId": proposed["metadata"]["interruptId"], "approved": True,
    }).json()
    assert approved["status"] == "completed"
    scheduled = _query(client, "컴네 복습 일정을 24일 오전 10시에 시간표에 넣어줘",
                       threadId=proposed["threadId"]).json()
    assert scheduled["status"] == "awaiting_approval"
    assert scheduled["metadata"]["requestKind"] == "set_schedule"
    assert backend.create_count == 1
    finished = _query(client, "승인", threadId=proposed["threadId"], resume={
        "interruptId": scheduled["metadata"]["interruptId"], "approved": True,
    }).json()
    assert finished["status"] == "completed"
    assert backend.create_count == 1
    assert backend.schedule_count == 1
    store.close()


def test_atomic_update_clarification_cannot_switch_to_delete(tmp_path):
    from test_api_v4_mutations import MutationBackend, existing_meeting

    backend = MutationBackend()
    backend.todos["todo-meeting"] = existing_meeting(scheduled=True)
    client, _, store = _app(tmp_path,
        {"interpretation": {"status": "resolved", "operations": [{
            "kind": "update_todo", "inputs": {"target_query": "삼전 미팅"},
        }]}},
        {"interpretation": {"status": "resolved", "operations": [{
            "kind": "delete_todo", "inputs": {"target_query": "삼전 미팅"},
        }]}}, backend=backend)
    missing = _query(client, "삼전 미팅 수정해줘").json()
    assert missing["status"] == "needs_input"
    resumed = _query(client, "삭제해줘", threadId=missing["threadId"], resume={
        "interruptId": missing["metadata"]["interruptId"],
        "fields": {"change_request": "삭제해줘"},
    }).json()
    assert resumed["status"] == "needs_input"
    assert backend.delete_count == 0
    store.close()
