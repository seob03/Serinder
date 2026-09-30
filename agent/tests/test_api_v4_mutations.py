from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from serinder_agent.chat_store import ChatStore
from serinder_agent.backend_client import BackendError
from serinder_agent.config import Settings
from serinder_agent.main import create_app


REFERENCE_NOW = datetime(2026, 9, 21, 9, 0, tzinfo=ZoneInfo("Asia/Seoul"))


class StructuredRunnable:
    def __init__(self, output):
        self.output = output

    async def ainvoke(self, _messages):
        return deepcopy(self.output)


class StructuredModel:
    def __init__(self, output):
        self.output = output

    def with_structured_output(self, _schema, **_kwargs):
        return StructuredRunnable(self.output)


class SequencedRunnable:
    def __init__(self, outputs):
        self.outputs = outputs

    async def ainvoke(self, _messages):
        return deepcopy(self.outputs.pop(0))


class SequencedModel:
    def __init__(self, *outputs):
        self.outputs = list(outputs)

    def with_structured_output(self, _schema, **_kwargs):
        return SequencedRunnable(self.outputs)


class MutationBackend:
    def __init__(self):
        self.todos: dict[str, dict] = {}
        self.create_count = 0
        self.schedule_count = 0
        self.update_count = 0
        self.delete_count = 0
        self.last_update_payload = None
        self.last_schedule_payload = None

    async def create_todo(self, _cookie, payload):
        self.create_count += 1
        todo_id = f"todo-{self.create_count}"
        self.todos[todo_id] = {
            "id": todo_id,
            "type": "PERSONAL_TODO",
            "title": payload["title"],
            "scheduledDate": payload.get("originalDate"),
            "originalStartsAt": payload.get("originalDate"),
            "plannedStartAt": None,
            "plannedEndAt": None,
            "courseName": payload.get("subject"),
            "completed": False,
            "inLibrary": False,
        }
        return deepcopy(self.todos[todo_id])

    async def mutate_schedule(self, _cookie, todo_id, payload):
        self.schedule_count += 1
        self.last_schedule_payload = deepcopy(payload)
        todo = self.todos[todo_id]
        operation = payload["operation"]
        if operation == "set_time":
            todo["plannedStartAt"] = payload["start"]
            todo["plannedEndAt"] = payload["end"]
            todo["scheduledDate"] = payload["start"][:10]
            todo["inLibrary"] = False
        elif operation == "clear_time":
            todo["plannedStartAt"] = None
            todo["plannedEndAt"] = None
            todo["inLibrary"] = False
        elif operation == "move_to_library":
            todo["plannedStartAt"] = None
            todo["plannedEndAt"] = None
            todo["scheduledDate"] = None
            todo["inLibrary"] = True
        elif operation == "move":
            todo["scheduledDate"] = payload["date"]
            todo["inLibrary"] = False
        return deepcopy(todo)

    async def update_todo(self, _cookie, todo_id, payload):
        self.update_count += 1
        self.last_update_payload = deepcopy(payload)
        todo = self.todos[todo_id]
        field_map = {
            "title": "title",
            "subject": "courseName",
            "dueDate": "originalStartsAt",
            "completed": "completed",
        }
        for source, target in field_map.items():
            if source in payload:
                todo[target] = payload[source]
        return deepcopy(todo)

    async def delete_todo(self, _cookie, todo_id):
        self.delete_count += 1
        self.todos.pop(todo_id, None)
        return {"deleted": True}

    async def get_todo_candidates(self, _cookie):
        return {"items": [deepcopy(item) for item in self.todos.values()]}

    async def get_planner_items(self, _cookie, _planner_range, **_kwargs):
        return {
            "scheduled": [
                deepcopy(item) for item in self.todos.values()
                if not item.get("inLibrary")
            ],
            "library": [
                deepcopy(item) for item in self.todos.values()
                if item.get("inLibrary")
            ],
        }


class FailingCandidateBackend(MutationBackend):
    async def get_todo_candidates(self, _cookie):
        raise BackendError("BACKEND_UNAVAILABLE", "backend unavailable")


class AuthFailingCreateBackend(MutationBackend):
    async def create_todo(self, _cookie, _payload):
        raise BackendError(
            "AUTH_REQUIRED",
            "로그인이 만료되었거나 권한이 없습니다.",
            403,
        )


def existing_meeting(*, scheduled: bool = True) -> dict:
    return {
        "id": "todo-meeting",
        "type": "PERSONAL_TODO",
        "title": "삼전 미팅",
        "scheduledDate": "2026-09-22",
        "originalStartsAt": "2026-09-22",
        "plannedStartAt": "2026-09-22T10:00:00+09:00" if scheduled else None,
        "plannedEndAt": "2026-09-22T11:00:00+09:00" if scheduled else None,
        "courseName": None,
        "completed": False,
        "inLibrary": False,
    }


def test_v4_scheduled_todo_waits_for_approval_executes_once_and_replays_safely(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    model = StructuredModel({
        "kind": "create_todo",
        "inputs": {
            "title": "미팅",
            "timing": {
                "kind": "scheduled",
                "date": "내일",
                "start": "10:00",
            },
        },
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
        now_provider=lambda: REFERENCE_NOW,
    )

    with TestClient(app) as client:
        proposed = client.post(
            "/agent/query",
            json={"question": "내일 오전 10시에 미팅 잡아줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-mutation"},
        )

        assert proposed.status_code == 200
        proposal = proposed.json()
        assert proposal["status"] == "awaiting_approval"
        assert proposal["metadata"]["pendingKind"] == "approval"
        assert proposal["metadata"]["graphVersion"] == "v4"
        assert "미팅" in proposal["answer"]
        assert "10:00" in proposal["answer"]
        assert backend.create_count == 0
        assert backend.schedule_count == 0

        resume_payload = {
            "question": "승인",
            "engine": "v4",
            "threadId": proposal["threadId"],
            "resume": {
                "interruptId": proposal["metadata"]["interruptId"],
                "approved": True,
            },
        }
        approved = client.post(
            "/agent/query",
            json=resume_payload,
            headers={"Cookie": "JSESSIONID=v4-mutation"},
        )

        assert approved.status_code == 200
        result = approved.json()
        assert result["status"] == "completed"
        assert backend.create_count == 1
        assert backend.schedule_count == 1
        assert backend.todos["todo-1"]["scheduledDate"] == backend.todos["todo-1"]["plannedStartAt"][:10]
        assert result["data"]["sections"][0]["items"] == [{
            "title": "미팅",
            "date": result["data"]["sections"][0]["items"][0]["date"],
            "date_label": "날짜",
            "start": "10:00",
            "end": "11:00",
            "completed": False,
            "course_name": None,
        }]
        assert "todo-1" not in approved.text

        replayed = client.post(
            "/agent/query",
            json=resume_payload,
            headers={"Cookie": "JSESSIONID=v4-mutation"},
        )

        assert replayed.status_code == 200
        assert replayed.json()["status"] == "completed"
        assert backend.create_count == 1
        assert backend.schedule_count == 1

    store.close()


def test_v4_create_auth_failure_is_not_hidden_as_generic_save_error(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = AuthFailingCreateBackend()
    model = StructuredModel({
        "kind": "create_todo",
        "inputs": {
            "title": "미팅",
            "timing": {
                "kind": "scheduled",
                "date": "2026-09-23",
                "start": "10:00",
            },
        },
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        proposed = client.post(
            "/agent/query",
            json={"question": "내일 오전 10시에 미팅 잡아줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=expired-v4"},
        ).json()
        failed = client.post(
            "/agent/query",
            json={
                "question": "승인",
                "engine": "v4",
                "threadId": proposed["threadId"],
                "resume": {
                    "interruptId": proposed["metadata"]["interruptId"],
                    "approved": True,
                },
            },
            headers={"Cookie": "JSESSIONID=expired-v4"},
        ).json()

        assert failed["status"] == "error"
        assert "로그인" in failed["answer"]
        assert "변경을 저장하지 못했어요" not in failed["answer"]
        assert backend.schedule_count == 0

    store.close()


def test_v4_update_resolves_target_then_waits_for_approval(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    backend.todos["todo-private-1"] = {
        "id": "todo-private-1",
        "type": "PERSONAL_TODO",
        "title": "과제 복습",
        "scheduledDate": None,
        "originalStartsAt": "2026-09-22T15:00:00Z",
        "plannedStartAt": None,
        "plannedEndAt": None,
        "courseName": None,
        "completed": False,
        "inLibrary": False,
    }
    model = StructuredModel({
        "kind": "update_todo",
        "inputs": {
            "target_query": "과제 복습",
            "title": "과제 최종 복습",
            "date": "이번 주 금요일",
            "date_role": "placement",
        },
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
        now_provider=lambda: REFERENCE_NOW,
    )

    with TestClient(app) as client:
        proposed = client.post(
            "/agent/query",
                json={
                    "question": "과제 복습 제목을 과제 최종 복습으로 바꾸고 이번 주 금요일로 옮겨줘",
                    "engine": "v4",
                },
            headers={"Cookie": "JSESSIONID=v4-update"},
        ).json()

        assert proposed["status"] == "awaiting_approval"
        assert "제목 → 과제 최종 복습" in proposed["answer"]
        assert "배치일 → 2026-09-25" in proposed["answer"]
        assert backend.update_count == 0
        approved = client.post(
            "/agent/query",
            json={
                "question": "승인",
                "engine": "v4",
                "threadId": proposed["threadId"],
                "resume": {
                    "interruptId": proposed["metadata"]["interruptId"],
                    "approved": True,
                },
            },
            headers={"Cookie": "JSESSIONID=v4-update"},
        ).json()

        assert approved["status"] == "completed"
        assert backend.update_count == 1
        assert backend.last_update_payload == {
            "title": "과제 최종 복습",
        }
        assert backend.schedule_count == 1
        assert backend.last_schedule_payload == {
            "operation": "move",
            "date": "2026-09-25",
        }
        assert backend.todos["todo-private-1"]["title"] == "과제 최종 복습"
        assert backend.todos["todo-private-1"]["scheduledDate"] == "2026-09-25"
        assert "todo-private-1" not in str(approved)

    store.close()


def test_v4_deadline_update_ignores_stale_timetable_placement_on_readback(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    backend.todos["todo-deadline"] = {
        "id": "todo-deadline",
        "type": "PERSONAL_TODO",
        "title": "보고서 제출",
        "scheduledDate": "2026-09-23",
        "originalStartsAt": "2026-09-22T15:00:00Z",
        "plannedStartAt": None,
        "plannedEndAt": None,
        "courseName": None,
        "completed": False,
        "inLibrary": False,
    }
    model = StructuredModel({
        "kind": "update_todo",
        "inputs": {
            "target_query": "보고서 제출",
            "date": "이번 주 금요일",
            "date_role": "deadline",
        },
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
        now_provider=lambda: REFERENCE_NOW,
    )

    with TestClient(app) as client:
        proposed = client.post(
            "/agent/query",
            json={"question": "보고서 제출 마감일을 이번 주 금요일로 바꿔줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-deadline"},
        ).json()
        approved = client.post(
            "/agent/query",
            json={
                "question": "승인",
                "engine": "v4",
                "threadId": proposed["threadId"],
                "resume": {
                    "interruptId": proposed["metadata"]["interruptId"],
                    "approved": True,
                },
            },
            headers={"Cookie": "JSESSIONID=v4-deadline"},
        ).json()

        assert proposed["status"] == "awaiting_approval"
        assert "마감일 → 2026-09-25" in proposed["answer"]
        assert approved["status"] == "completed"
        assert backend.last_update_payload == {"dueDate": "2026-09-25"}
        assert backend.todos["todo-deadline"]["originalStartsAt"] == "2026-09-25"
        assert backend.todos["todo-deadline"]["scheduledDate"] == "2026-09-23"

    store.close()


def test_v4_date_only_schedule_move_places_todo_without_inventing_time(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    backend.todos["todo-grocery"] = {
        "id": "todo-grocery",
        "type": "PERSONAL_TODO",
        "title": "장보기",
        "scheduledDate": None,
        "originalStartsAt": "2026-09-22T15:00:00Z",
        "plannedStartAt": None,
        "plannedEndAt": None,
        "courseName": None,
        "completed": False,
        "inLibrary": True,
    }
    model = StructuredModel({
        "kind": "move_schedule",
        "inputs": {
            "target_query": "장보기",
            "date": "이번 주 금요일",
            "start": None,
        },
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
        now_provider=lambda: REFERENCE_NOW,
    )

    with TestClient(app) as client:
        proposed = client.post(
            "/agent/query",
            json={"question": "장보기를 이번 주 금요일 시간표로 옮겨줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-date-only-place"},
        ).json()
        approved = client.post(
            "/agent/query",
            json={
                "question": "승인",
                "engine": "v4",
                "threadId": proposed["threadId"],
                "resume": {
                    "interruptId": proposed["metadata"]["interruptId"],
                    "approved": True,
                },
            },
            headers={"Cookie": "JSESSIONID=v4-date-only-place"},
        ).json()

        assert proposed["status"] == "awaiting_approval"
        assert "배치일 → 2026-09-25" in proposed["answer"]
        assert approved["status"] == "completed"
        assert backend.last_schedule_payload == {
            "operation": "move",
            "date": "2026-09-25",
        }
        assert backend.todos["todo-grocery"]["plannedStartAt"] is None
        assert backend.todos["todo-grocery"]["plannedEndAt"] is None

    store.close()


def test_v4_target_lookup_failure_returns_safe_error_without_write(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = FailingCandidateBackend()
    model = StructuredModel({
        "kind": "delete_todo",
        "inputs": {"target_query": "과제"},
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        response = client.post(
            "/agent/query",
            json={"question": "과제 삭제해줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-read-failure"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "error"
        assert backend.delete_count == 0

    store.close()


def test_v4_delete_resolves_target_and_verifies_removal(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    backend.todos["todo-private-2"] = {
        "id": "todo-private-2",
        "type": "PERSONAL_TODO",
        "title": "버릴 메모",
        "scheduledDate": None,
        "plannedStartAt": None,
        "plannedEndAt": None,
        "courseName": None,
        "completed": False,
        "inLibrary": True,
    }
    model = StructuredModel({
        "kind": "delete_todo",
        "inputs": {"target_query": "버릴 메모"},
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        proposed = client.post(
            "/agent/query",
            json={"question": "버릴 메모 삭제해줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-delete"},
        ).json()
        assert proposed["status"] == "awaiting_approval"
        assert backend.delete_count == 0

        approved = client.post(
            "/agent/query",
            json={
                "question": "승인",
                "engine": "v4",
                "threadId": proposed["threadId"],
                "resume": {
                    "interruptId": proposed["metadata"]["interruptId"],
                    "approved": True,
                },
            },
            headers={"Cookie": "JSESSIONID=v4-delete"},
        ).json()

        assert approved["status"] == "completed"
        assert backend.delete_count == 1
        assert "todo-private-2" not in backend.todos
        assert approved["data"]["sections"] == []

    store.close()


def test_v4_ambiguous_update_selects_one_candidate_before_approval(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    for suffix, day in (("a", "2026-09-24"), ("b", "2026-09-25")):
        backend.todos[f"todo-private-{suffix}"] = {
            "id": f"todo-private-{suffix}",
            "type": "PERSONAL_TODO",
            "title": "과제 복습",
            "scheduledDate": day,
            "plannedStartAt": None,
            "plannedEndAt": None,
            "courseName": None,
            "completed": False,
            "inLibrary": False,
        }
    model = StructuredModel({
        "kind": "update_todo",
        "inputs": {"target_query": "과제 복습", "completed": True},
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        choice = client.post(
            "/agent/query",
            json={"question": "과제 복습 완료 처리해줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-choice"},
        ).json()
        assert choice["status"] == "needs_input"
        assert choice["metadata"]["pendingKind"] == "selection"
        assert len(choice["metadata"]["candidates"]) == 2

        proposed = client.post(
            "/agent/query",
            json={
                "question": "2번",
                "engine": "v4",
                "threadId": choice["threadId"],
                "resume": {
                    "interruptId": choice["metadata"]["interruptId"],
                    "selection": 2,
                },
            },
            headers={"Cookie": "JSESSIONID=v4-choice"},
        ).json()
        assert proposed["status"] == "awaiting_approval"
        assert proposed["metadata"]["interruptId"] != choice["metadata"]["interruptId"]

        stale = client.post(
            "/agent/query",
            json={
                "question": "승인",
                "engine": "v4",
                "threadId": choice["threadId"],
                "resume": {
                    "interruptId": choice["metadata"]["interruptId"],
                    "approved": True,
                },
            },
            headers={"Cookie": "JSESSIONID=v4-choice"},
        ).json()
        assert stale["status"] == "error"
        assert backend.update_count == 0

        approved = client.post(
            "/agent/query",
            json={
                "question": "승인",
                "engine": "v4",
                "threadId": choice["threadId"],
                "resume": {
                    "interruptId": proposed["metadata"]["interruptId"],
                    "approved": True,
                },
            },
            headers={"Cookie": "JSESSIONID=v4-choice"},
        ).json()
        assert approved["status"] == "completed"
        assert backend.todos["todo-private-a"]["completed"] is False
        assert backend.todos["todo-private-b"]["completed"] is True

    store.close()


def test_v4_candidate_requery_prepares_a_new_proposal_without_writing(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    for todo_id, title in (("private-review", "과제 복습"), ("private-submit", "과제 제출")):
        backend.todos[todo_id] = {
            "id": todo_id,
            "type": "PERSONAL_TODO",
            "title": title,
            "scheduledDate": None,
            "plannedStartAt": None,
            "plannedEndAt": None,
            "courseName": None,
            "completed": False,
            "inLibrary": True,
        }
    model = StructuredModel({
        "kind": "delete_todo",
        "inputs": {"target_query": "과제"},
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        choice = client.post(
            "/agent/query",
            json={"question": "과제 삭제해줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-requery"},
        ).json()
        assert choice["status"] == "needs_input"

        proposed = client.post(
            "/agent/query",
            json={
                "question": "제출",
                "engine": "v4",
                "threadId": choice["threadId"],
                "resume": {
                    "interruptId": choice["metadata"]["interruptId"],
                    "requery": "제출",
                },
            },
            headers={"Cookie": "JSESSIONID=v4-requery"},
        ).json()

        assert proposed["status"] == "awaiting_approval"
        assert "과제 제출" in proposed["answer"]
        assert backend.delete_count == 0

    store.close()


def test_v4_empty_target_result_allows_requery(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    backend.todos["private-submit"] = {
        "id": "private-submit",
        "type": "PERSONAL_TODO",
        "title": "과제 제출",
        "scheduledDate": None,
        "plannedStartAt": None,
        "plannedEndAt": None,
        "courseName": None,
        "completed": False,
        "inLibrary": True,
    }
    model = StructuredModel({
        "kind": "delete_todo",
        "inputs": {"target_query": "없는 Todo"},
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        missing = client.post(
            "/agent/query",
            json={"question": "없는 Todo 삭제해줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-empty-requery"},
        ).json()
        assert missing["status"] == "needs_input"
        assert missing["metadata"]["pendingKind"] == "selection"
        assert missing["metadata"]["candidates"] == []
        assert missing["metadata"]["allowRequery"] is True

        proposed = client.post(
            "/agent/query",
            json={
                "question": "과제 제출",
                "engine": "v4",
                "threadId": missing["threadId"],
                "resume": {
                    "interruptId": missing["metadata"]["interruptId"],
                    "requery": "과제 제출",
                },
            },
            headers={"Cookie": "JSESSIONID=v4-empty-requery"},
        ).json()
        assert proposed["status"] == "awaiting_approval"
        assert "과제 제출 삭제" in proposed["answer"]

    store.close()


def test_v4_rejected_proposal_never_writes(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    model = StructuredModel({
        "kind": "create_todo",
        "inputs": {"title": "취소할 Todo", "timing": {"kind": "unscheduled"}},
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        proposed = client.post(
            "/agent/query",
            json={"question": "취소할 Todo 만들어줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-cancel"},
        ).json()
        cancelled = client.post(
            "/agent/query",
            json={
                "question": "취소",
                "engine": "v4",
                "threadId": proposed["threadId"],
                "resume": {
                    "interruptId": proposed["metadata"]["interruptId"],
                    "approved": False,
                },
            },
            headers={"Cookie": "JSESSIONID=v4-cancel"},
        ).json()

        assert cancelled["status"] == "cancelled"
        assert backend.create_count == 0

    store.close()


def test_v4_missing_create_title_can_be_supplied_without_replanning(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    model = StructuredModel({
        "kind": "create_todo",
        "inputs": {"title": None, "timing": {"kind": "unscheduled"}},
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        missing = client.post(
            "/agent/query",
            json={"question": "Todo 하나 만들어줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-missing"},
        ).json()
        assert missing["status"] == "needs_input"
        assert missing["metadata"]["inputSchema"]["fields"][0]["name"] == "title"

        proposed = client.post(
            "/agent/query",
            json={
                "question": "제목: 장보기",
                "engine": "v4",
                "threadId": missing["threadId"],
                "resume": {
                    "interruptId": missing["metadata"]["interruptId"],
                    "title": "장보기",
                },
            },
            headers={"Cookie": "JSESSIONID=v4-missing"},
        ).json()
        assert proposed["status"] == "awaiting_approval"
        assert "장보기" in proposed["answer"]
        assert backend.create_count == 0

    store.close()


def test_v4_missing_schedule_fields_are_completed_before_proposal(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    model = StructuredModel({
        "kind": "create_todo",
        "inputs": {
            "title": "미팅",
            "timing": {"kind": "scheduled", "date": None, "start": None},
        },
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        missing = client.post(
            "/agent/query",
            json={"question": "미팅 시간표에 넣어줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-missing-time"},
        ).json()
        assert missing["status"] == "needs_input"
        assert {
            field["name"] for field in missing["metadata"]["inputSchema"]["fields"]
        } == {"date", "start"}

        proposed = client.post(
            "/agent/query",
            json={
                "question": "날짜: 2026-09-24, 시작 시간: 10:00",
                "engine": "v4",
                "threadId": missing["threadId"],
                "resume": {
                    "interruptId": missing["metadata"]["interruptId"],
                    "date": "2026-09-24",
                    "start": "10:00",
                },
            },
            headers={"Cookie": "JSESSIONID=v4-missing-time"},
        ).json()

        assert proposed["status"] == "awaiting_approval"
        assert "2026-09-24 10:00–11:00" in proposed["answer"]
        assert backend.create_count == 0
        assert backend.schedule_count == 0

    store.close()


def test_v4_move_schedule_accepts_nested_date_resume_and_updates_existing_todo(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    backend.todos["todo-meeting"] = existing_meeting()
    model = StructuredModel({
        "kind": "move_schedule",
        "inputs": {
            "target_query": "삼전 미팅",
            "date": None,
            "start": "12:00",
        },
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        missing = client.post(
            "/agent/query",
            json={"question": "삼전 미팅을 오후 12시로 옮겨줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-move-missing-date"},
        ).json()
        assert missing["status"] == "needs_input"
        assert missing["metadata"]["inputSchema"]["fields"] == [{
            "name": "date",
            "label": "날짜",
            "type": "date",
        }]

        proposed = client.post(
            "/agent/query",
            json={
                "question": "날짜: 2026-09-22",
                "engine": "v4",
                "threadId": missing["threadId"],
                "resume": {
                    "interruptId": missing["metadata"]["interruptId"],
                    "fields": {"date": "2026-09-22"},
                },
            },
            headers={"Cookie": "JSESSIONID=v4-move-missing-date"},
        ).json()
        assert proposed["status"] == "awaiting_approval"
        assert "12:00–13:00" in proposed["answer"]
        assert backend.schedule_count == 0

        completed = client.post(
            "/agent/query",
            json={
                "question": "승인",
                "engine": "v4",
                "threadId": proposed["threadId"],
                "resume": {
                    "interruptId": proposed["metadata"]["interruptId"],
                    "approved": True,
                },
            },
            headers={"Cookie": "JSESSIONID=v4-move-missing-date"},
        ).json()

        assert completed["status"] == "completed"
        assert backend.schedule_count == 1
        assert backend.todos["todo-meeting"]["plannedStartAt"] == "2026-09-22T12:00:00+09:00"

    store.close()


@pytest.mark.parametrize(("request_output", "scheduled", "expected_operation"), [
    ({
        "kind": "set_schedule",
        "inputs": {
            "target_query": "삼전 미팅",
            "date": "2026-09-23",
            "start": "09:00",
        },
    }, False, "set_time"),
    ({
        "kind": "resize_schedule",
        "inputs": {"target_query": "삼전 미팅", "duration_minutes": 90},
    }, True, "set_time"),
    ({
        "kind": "clear_schedule",
        "inputs": {"target_query": "삼전 미팅", "mode": "time_only"},
    }, True, "clear_time"),
    ({
        "kind": "clear_schedule",
        "inputs": {"target_query": "삼전 미팅", "mode": "move_to_library"},
    }, True, "move_to_library"),
])
def test_v4_fixed_schedule_workflows_resolve_existing_todo_and_execute(
    tmp_path,
    request_output,
    scheduled,
    expected_operation,
):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    backend.todos["todo-meeting"] = existing_meeting(scheduled=scheduled)
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=StructuredModel(request_output),
    )

    with TestClient(app) as client:
        proposed = client.post(
            "/agent/query",
            json={"question": "삼전 미팅 일정 변경", "engine": "v4"},
            headers={"Cookie": f"JSESSIONID=v4-{request_output['kind']}-{expected_operation}"},
        ).json()
        assert proposed["status"] == "awaiting_approval"
        assert proposed["intent"] == "schedule_mutation"
        assert backend.schedule_count == 0

        completed = client.post(
            "/agent/query",
            json={
                "question": "승인",
                "engine": "v4",
                "threadId": proposed["threadId"],
                "resume": {
                    "interruptId": proposed["metadata"]["interruptId"],
                    "approved": True,
                },
            },
            headers={"Cookie": f"JSESSIONID=v4-{request_output['kind']}-{expected_operation}"},
        ).json()

        assert completed["status"] == "completed"
        assert backend.schedule_count == 1
        assert backend.last_schedule_payload["operation"] == expected_operation

    store.close()


def test_v4_schedule_target_not_found_offers_requery(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=StructuredModel({
            "kind": "move_schedule",
            "inputs": {
                "target_query": "없는 미팅",
                "date": "2026-09-22",
                "start": "12:00",
            },
        }),
    )

    with TestClient(app) as client:
        response = client.post(
            "/agent/query",
            json={"question": "없는 미팅을 오늘 12시로 옮겨줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-schedule-not-found"},
        ).json()

    assert response["status"] == "needs_input"
    assert response["intent"] == "schedule_mutation"
    assert response["metadata"]["pendingKind"] == "selection"
    assert response["metadata"]["selectionType"] == "todo"
    assert response["metadata"]["allowRequery"] is True
    assert response["metadata"]["candidates"] == []
    store.close()


def test_v4_invalid_schedule_start_can_be_corrected_in_same_workflow(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    model = StructuredModel({
        "kind": "create_todo",
        "inputs": {
            "title": "미팅",
            "timing": {
                "kind": "scheduled",
                "date": "2026-09-24",
                "start": "10:15",
            },
        },
    })
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        invalid = client.post(
            "/agent/query",
            json={"question": "24일 10시 15분에 미팅 잡아줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-invalid-time"},
        ).json()
        assert invalid["status"] == "needs_input"
        assert invalid["metadata"]["inputSchema"]["fields"][0]["name"] == "start"

        proposed = client.post(
            "/agent/query",
            json={
                "question": "시작 시간: 10:30",
                "engine": "v4",
                "threadId": invalid["threadId"],
                "resume": {
                    "interruptId": invalid["metadata"]["interruptId"],
                    "start": "10:30",
                },
            },
            headers={"Cookie": "JSESSIONID=v4-invalid-time"},
        ).json()
        assert proposed["status"] == "awaiting_approval"
        assert "10:30–11:30" in proposed["answer"]
        assert backend.create_count == 0

    store.close()


def test_v4_missing_update_changes_accepts_followup_detail(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    backend = MutationBackend()
    backend.todos["todo-update-detail"] = {
        "id": "todo-update-detail",
        "type": "PERSONAL_TODO",
        "title": "과제 복습",
        "scheduledDate": None,
        "plannedStartAt": None,
        "plannedEndAt": None,
        "courseName": None,
        "completed": False,
        "inLibrary": True,
    }
    model = SequencedModel(
        {
            "kind": "update_todo",
            "inputs": {"target_query": "과제 복습"},
        },
        {
            "kind": "update_todo",
            "inputs": {"target_query": None, "title": "과제 최종 복습"},
        },
    )
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )

    with TestClient(app) as client:
        missing = client.post(
            "/agent/query",
            json={"question": "과제 복습 수정해줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-update-detail"},
        ).json()
        assert missing["status"] == "needs_input"
        assert missing["metadata"]["inputSchema"]["fields"] == [{
            "name": "change_request",
            "label": "변경 내용",
            "type": "textarea",
            "placeholder": "예: 제목을 과제 최종 복습으로 변경",
        }]

        proposed = client.post(
            "/agent/query",
            json={
                "question": "변경 내용: 제목을 과제 최종 복습으로 변경",
                "engine": "v4",
                "threadId": missing["threadId"],
                "resume": {
                    "interruptId": missing["metadata"]["interruptId"],
                    "fields": {"change_request": "제목을 과제 최종 복습으로 변경"},
                },
            },
            headers={"Cookie": "JSESSIONID=v4-update-detail"},
        ).json()

        assert proposed["status"] == "awaiting_approval"
        assert "제목 → 과제 최종 복습" in proposed["answer"]
        assert backend.update_count == 0

    store.close()


def test_v4_pending_approval_survives_server_restart(tmp_path):
    db_path = tmp_path / "agent.sqlite3"
    backend = MutationBackend()
    model = StructuredModel({
        "kind": "create_todo",
        "inputs": {"title": "재시작 후 생성", "timing": {"kind": "unscheduled"}},
    })
    store = ChatStore(db_path)
    app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=object(),
        v4_model=model,
    )
    with TestClient(app) as client:
        proposed = client.post(
            "/agent/query",
            json={"question": "재시작 후 생성 Todo 만들어줘", "engine": "v4"},
            headers={"Cookie": "JSESSIONID=v4-restart"},
        ).json()
    store.close()

    restarted_store = ChatStore(db_path)
    restarted_app = create_app(
        backend,
        Settings(openai_api_key=None),
        chat_store=restarted_store,
        v3_planner=object(),
        v4_model=model,
    )
    with TestClient(restarted_app) as client:
        approved = client.post(
            "/agent/query",
            json={
                "question": "승인",
                "engine": "v4",
                "threadId": proposed["threadId"],
                "resume": {
                    "interruptId": proposed["metadata"]["interruptId"],
                    "approved": True,
                },
            },
            headers={"Cookie": "JSESSIONID=v4-restart"},
        ).json()

        assert approved["status"] == "completed"
        assert backend.create_count == 1

    restarted_store.close()
