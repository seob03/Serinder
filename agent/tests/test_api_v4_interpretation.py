from copy import deepcopy
from contextlib import nullcontext
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from serinder_agent.chat_store import ChatStore
from serinder_agent.config import Settings
from serinder_agent.main import create_app
import serinder_agent.main as main_module


REFERENCE_NOW = datetime(2026, 9, 21, 9, 0, tzinfo=ZoneInfo("Asia/Seoul"))


class NoBusinessBackend:
    def __init__(self):
        self.calls = 0

    def __getattr__(self, _name):
        self.calls += 1
        raise AssertionError("interpretation result must not call backend")


class SequenceModel:
    def __init__(self, *outputs):
        self.outputs = list(outputs)
        self.seen_messages = []

    def with_structured_output(self, _schema, **_kwargs):
        return self

    async def ainvoke(self, messages):
        self.seen_messages.append(messages)
        return deepcopy(self.outputs.pop(0))


def _app(tmp_path, *outputs, backend=None):
    backend = backend or NoBusinessBackend()
    store = ChatStore(tmp_path / "agent.sqlite3")
    app = create_app(
        backend, Settings(openai_api_key=None, v4_interpretation_mode="atomic"),
        chat_store=store, v3_planner=object(), v4_model=SequenceModel(*outputs),
        now_provider=lambda: REFERENCE_NOW,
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


def test_manual_v4_trace_records_atomic_parser_usage(monkeypatch, tmp_path):
    class Span:
        def __init__(self):
            self.attributes = {}

        def set_attribute(self, key, value):
            self.attributes[key] = value

    span = Span()
    monkeypatch.setattr(main_module, "agent_query_span", lambda *_args, **_kwargs: nullcontext(span))
    client, _, store = _app(tmp_path, {
        "raw": {"usage_metadata": {"input_tokens": 80, "output_tokens": 20,
                                   "input_token_details": {"cache_read": 10}}},
        "parsed": {"interpretation": {"status": "unsupported", "category": "out_of_scope",
                                      "request_excerpt": "갈비탕 메뉴"}},
        "parsing_error": None,
    })
    response = _query(client, "갈비탕 메뉴 알려줘").json()
    assert response["status"] == "error"
    assert span.attributes["serinder.parser.version"] == "atomic-v1"
    assert span.attributes["serinder.interpretation.status"] == "unsupported"
    assert span.attributes["serinder.interpretation.input_tokens"] == 80
    assert span.attributes["serinder.interpretation.output_tokens"] == 20
    assert span.attributes["serinder.interpretation.cache_tokens"] == 10
    assert span.attributes["serinder.interpretation.retry_count"] == 0
    assert span.attributes["serinder.interpretation.latency_ms"] >= 0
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
    assert proposed["metadata"]["parserVersion"] == "atomic-v1"
    approved = _query(client, "승인", threadId=proposed["threadId"], resume={
        "interruptId": proposed["metadata"]["interruptId"], "approved": True,
    }).json()
    assert approved["status"] == "completed"
    assert approved["metadata"]["parserVersion"] == "atomic-v1"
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


def test_mixed_request_needs_scope_then_existing_write_approval(tmp_path):
    from test_api_v4_mutations import MutationBackend

    backend = MutationBackend()
    client, _, store = _app(tmp_path, {"interpretation": {
        "status": "partially_supported",
        "supported_operations": [{"kind": "create_todo", "inputs": {"title": "장보기"}}],
        "unsupported_parts": [{"status": "unsupported", "category": "out_of_scope",
                               "request_excerpt": "갈비탕 메뉴"}],
    }}, backend=backend)
    scope = _query(client, "장보기 Todo 만들고 갈비탕 메뉴 알려줘").json()
    assert scope["status"] == "needs_input"
    assert backend.create_count == 0
    assert scope["metadata"]["inputSchema"]["fields"][0]["name"] == "supported_only"

    proposed = _query(client, "예", threadId=scope["threadId"], resume={
        "interruptId": scope["metadata"]["interruptId"], "fields": {"supported_only": "예"},
    }).json()
    assert proposed["status"] == "awaiting_approval"
    assert proposed["metadata"]["interruptId"] != scope["metadata"]["interruptId"]
    assert backend.create_count == 0

    replay_scope = _query(client, "예", threadId=scope["threadId"], resume={
        "interruptId": scope["metadata"]["interruptId"], "fields": {"supported_only": "예"},
    }).json()
    assert replay_scope["status"] == "awaiting_approval"
    assert backend.create_count == 0

    approved = _query(client, "승인", threadId=scope["threadId"], resume={
        "interruptId": proposed["metadata"]["interruptId"], "approved": True,
    }).json()
    assert approved["status"] == "completed"
    assert backend.create_count == 1
    assert _query(client, "승인", threadId=scope["threadId"], resume={
        "interruptId": scope["metadata"]["interruptId"], "approved": True,
    }).json()["status"] == "completed"
    assert backend.create_count == 1
    store.close()


def test_scope_cancel_and_fake_approval_never_write(tmp_path):
    from test_api_v4_mutations import MutationBackend

    backend = MutationBackend()
    payload = {"interpretation": {
        "status": "partially_supported",
        "supported_operations": [{"kind": "create_todo", "inputs": {"title": "장보기"}}],
        "unsupported_parts": [{"status": "unsupported", "category": "out_of_scope",
                               "request_excerpt": "갈비탕 메뉴"}],
    }}
    client, _, store = _app(tmp_path, payload, backend=backend)
    scope = _query(client, "장보기와 갈비탕 메뉴",).json()
    invalid = _query(client, "승인", threadId=scope["threadId"], resume={
        "interruptId": scope["metadata"]["interruptId"], "approved": True,
    }).json()
    assert invalid["status"] == "error"
    assert backend.create_count == 0
    cancelled = _query(client, "아니오", threadId=scope["threadId"], resume={
        "interruptId": scope["metadata"]["interruptId"], "fields": {"supported_only": "아니오"},
    }).json()
    assert cancelled["status"] == "cancelled"
    assert backend.create_count == 0
    store.close()


def test_new_question_invalidates_pending_change_even_if_new_request_is_unsupported(tmp_path):
    from test_api_v4_mutations import MutationBackend

    backend = MutationBackend()
    client, _, store = _app(tmp_path,
        {"interpretation": {"status": "resolved", "operations": [{
            "kind": "create_todo", "inputs": {"title": "장보기"},
        }]}},
        {"interpretation": {"status": "unsupported", "category": "out_of_scope",
                            "request_excerpt": "갈비탕 메뉴"}}, backend=backend)
    proposal = _query(client, "장보기 Todo 만들어줘").json()
    assert proposal["status"] == "awaiting_approval"
    unsupported = _query(client, "갈비탕 메뉴 알려줘", threadId=proposal["threadId"]).json()
    assert unsupported["status"] == "error"
    stale = _query(client, "승인", threadId=proposal["threadId"], resume={
        "interruptId": proposal["metadata"]["interruptId"], "approved": True,
    }).json()
    assert stale["metadata"]["executionStatus"] == "INTERRUPT_MISMATCH"
    assert backend.create_count == 0
    store.close()


def test_atomic_update_supplement_uses_saved_parser_after_legacy_rollback(tmp_path):
    from test_api_v4_mutations import MutationBackend, existing_meeting

    backend = MutationBackend()
    backend.todos["todo-meeting"] = existing_meeting(scheduled=True)
    db = tmp_path / "rollback.sqlite3"
    atomic_store = ChatStore(db)
    atomic_app = create_app(
        backend, Settings(openai_api_key=None, v4_interpretation_mode="atomic"),
        chat_store=atomic_store, v3_planner=object(),
        v4_model=SequenceModel({"interpretation": {"status": "resolved", "operations": [{
            "kind": "update_todo", "inputs": {"target_query": "삼전 미팅"},
        }]}}),
    )
    first = _query(TestClient(atomic_app), "삼전 미팅 수정해줘").json()
    assert first["status"] == "needs_input"

    legacy_store = ChatStore(db)
    legacy_app = create_app(
        backend, Settings(openai_api_key=None, v4_interpretation_mode="legacy"),
        chat_store=legacy_store, v3_planner=object(),
        v4_model=SequenceModel({"interpretation": {"status": "resolved", "operations": [{
            "kind": "update_todo", "inputs": {"target_query": "삼전 미팅", "title": "새 제목"},
        }]}}),
    )
    resumed = _query(TestClient(legacy_app), "제목 바꿔줘", threadId=first["threadId"], resume={
        "interruptId": first["metadata"]["interruptId"],
        "fields": {"change_request": "제목을 새 제목으로 바꿔줘"},
    }).json()
    assert resumed["status"] == "awaiting_approval"
    atomic_store.close()
    legacy_store.close()


def test_clarification_keeps_original_question_and_reference_time(tmp_path):
    client, backend, store = _app(tmp_path,
        {"interpretation": {"status": "needs_clarification", "reason": "ambiguous_intent",
                            "question": "무엇을 변경할까요?"}},
        {"interpretation": {"status": "unsupported", "category": "unsupported_capability",
                            "request_excerpt": "이해 불가"}},
    )
    first = _query(client, "컴네 복습 조정해줘").json()
    second = _query(client, "시간을 24일 10시로", threadId=first["threadId"], resume={
        "interruptId": first["metadata"]["interruptId"],
        "fields": {"interpretation_answer": "시간을 24일 10시로"},
    }).json()
    assert second["status"] == "error"
    model = client.app.state.v4_model
    assert "컴네 복습 조정해줘" in model.seen_messages[1][1].content
    assert "시간을 24일 10시로" in model.seen_messages[1][1].content
    assert "reference_now" in model.seen_messages[1][1].content
    assert backend.calls == 0
    store.close()


def test_clarified_title_and_placement_change_is_one_todo_mutation(tmp_path):
    from test_api_v4_mutations import MutationBackend

    backend = MutationBackend()
    backend.todos["todo-grocery"] = {
        "id": "todo-grocery",
        "type": "PERSONAL_TODO",
        "title": "장보기",
        "scheduledDate": "2026-09-23",
        "originalStartsAt": "2026-09-23",
        "plannedStartAt": None,
        "plannedEndAt": None,
        "courseName": None,
        "completed": False,
        "inLibrary": False,
    }
    client, _, store = _app(
        tmp_path,
        {
            "interpretation": {
                "status": "needs_clarification",
                "reason": "ambiguous_intent",
                "question": (
                    "‘이번 주 금요일’로 옮기는 것이 장보기 Todo의 마감일 변경인가요, "
                    "아니면 시간표 배치일 변경인가요?"
                ),
            }
        },
        {
            "interpretation": {
                "status": "resolved",
                "operations": [
                    {
                        "kind": "update_todo",
                        "inputs": {
                            "target_query": "장보기",
                            "title": "채소 장보기",
                        },
                    },
                    {
                        "kind": "move_schedule",
                        "inputs": {
                            "target_query": "장보기",
                            "date": "이번 주 금요일",
                            "start": None,
                        },
                    },
                ],
            }
        },
        backend=backend,
    )

    clarification = _query(
        client,
        "장보기 제목을 채소 장보기로 바꾸고 이번 주 금요일로 옮겨줘",
    ).json()
    assert clarification["status"] == "needs_input"

    proposed = _query(
        client,
        "시간표 배치일 변경",
        threadId=clarification["threadId"],
        resume={
            "interruptId": clarification["metadata"]["interruptId"],
            "fields": {"interpretation_answer": "시간표 배치일 변경"},
        },
    ).json()

    assert proposed["status"] == "awaiting_approval"
    assert "제목 → 채소 장보기" in proposed["answer"]
    assert "배치일 → 2026-09-25" in proposed["answer"]

    approved = _query(
        client,
        "승인",
        threadId=clarification["threadId"],
        resume={
            "interruptId": proposed["metadata"]["interruptId"],
            "approved": True,
        },
    ).json()

    assert approved["status"] == "completed"
    assert backend.update_count == 1
    assert backend.schedule_count == 1
    assert backend.todos["todo-grocery"]["title"] == "채소 장보기"
    assert backend.todos["todo-grocery"]["scheduledDate"] == "2026-09-25"
    store.close()
