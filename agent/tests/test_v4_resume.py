from __future__ import annotations

import asyncio
from datetime import datetime
import json
import sqlite3

import pytest

from serinder_agent.v4.approval import Approval, approve
from serinder_agent.v4.changes import prepare_changes
from serinder_agent.v4.executor import execute_changes
from serinder_agent.v4.models import CreateTodoRequest
from serinder_agent.v4.persistence import (
    Ledger,
    OperationKey,
    SqliteMutationLedger,
    StateStore,
)
from serinder_agent.v4.verification import OperationOutcome, VerifiedItem
from serinder_agent.v4.workflows import WorkflowContext


NOW = datetime.fromisoformat("2026-09-21T12:00:00+09:00")


def approved_meeting():
    context = WorkflowContext(reference_now=NOW, timezone="Asia/Seoul")
    request = CreateTodoRequest(
        request_id="meeting-request",
        status="ready",
        kind="create_todo",
        reference_now=NOW,
        inputs={"title": "미팅", "timing": {
            "kind": "scheduled", "date": "2026-09-22", "start": "10:00",
        }},
    )
    changes = prepare_changes(request, context)
    return approve(changes, Approval(
        change_set_id=changes.id,
        request_revision=changes.request_revision,
        change_set_revision=changes.revision,
        digest=changes.approval_digest,
        owner="owner-1",
    ), "owner-1").change_set


class ResumeClient:
    def __init__(self, *, delay: float = 0):
        self.delay = delay
        self.create_count = 0
        self.placed_ids: list[str] = []
        self.todos: dict[str, dict] = {}

    async def create_todo(self, payload):
        self.create_count += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        item_id = f"created-{self.create_count}"
        self.todos[item_id] = {
            "id": item_id, "title": payload["title"],
            "scheduledDate": payload.get("originalDate"),
            "plannedStartAt": None, "plannedEndAt": None,
            "inLibrary": False, "completed": False,
        }
        return dict(self.todos[item_id])

    async def mutate_schedule(self, todo_id, payload):
        self.placed_ids.append(todo_id)
        item = self.todos[todo_id]
        item["plannedStartAt"] = payload["start"]
        item["plannedEndAt"] = payload["end"]
        return dict(item)

    async def get_todo(self, todo_id):
        item = self.todos.get(todo_id)
        return dict(item) if item else None


def test_state_store_is_owner_scoped_and_persists_across_instances(tmp_path):
    path = tmp_path / "agent.sqlite3"
    first = StateStore(path)
    first.save("owner-1", "thread-1", {"phase": "awaiting_approval", "revision": 3})
    first.close()

    restarted = StateStore(path)

    assert restarted.load("owner-1", "thread-1") == {
        "phase": "awaiting_approval", "revision": 3,
    }
    assert restarted.load("owner-2", "thread-1") is None
    restarted.close()


def test_state_store_rejects_credentials_and_never_writes_them(tmp_path):
    path = tmp_path / "agent.sqlite3"
    store = StateStore(path)

    with pytest.raises(ValueError, match="credential"):
        store.save("owner-1", "thread-1", {"cookie": "JSESSIONID=secret"})
    store.close()

    with sqlite3.connect(path) as connection:
        raw = " ".join(str(value) for row in connection.execute(
            "SELECT state_json FROM v4_states"
        ) for value in row)
    assert "JSESSIONID" not in raw
    assert "secret" not in raw


def test_operation_claim_is_atomic_across_store_instances(tmp_path):
    path = tmp_path / "agent.sqlite3"
    first = Ledger(path)
    second = Ledger(path)
    key = OperationKey(
        owner="owner-1", thread_id="thread-1",
        change_set_id="changes-1", operation_id="create",
    )

    claim_one = first.claim(key)
    claim_two = second.claim(key)

    assert claim_one is not None
    assert claim_two is None
    first.close()
    second.close()


@pytest.mark.asyncio
async def test_resume_after_creation_reuses_saved_id(tmp_path):
    path = tmp_path / "agent.sqlite3"
    changes = approved_meeting()
    store = Ledger(path)
    key = OperationKey(
        owner="owner-1", thread_id="thread-1",
        change_set_id=changes.id, operation_id="create",
    )
    store.record(key, {
        "operation_id": "create",
        "status": "success",
        "attempts": 1,
        "saved_id": "persisted-todo",
        "error_code": None,
        "outcome": OperationOutcome(
            operation_id="create", status="success", saved_ref="persisted-todo",
            item=VerifiedItem(saved_ref="persisted-todo", title="미팅"),
        ).model_dump(mode="json"),
    })
    client = ResumeClient()
    client.todos["persisted-todo"] = {
        "id": "persisted-todo", "title": "미팅", "scheduledDate": "2026-09-22",
        "plannedStartAt": None, "plannedEndAt": None, "inLibrary": False,
        "completed": False,
    }
    ledger = SqliteMutationLedger(
        store, owner="owner-1", thread_id="thread-1", change_set_id=changes.id,
    )

    result = await execute_changes(changes, client, ledger)

    assert client.create_count == 0
    assert client.placed_ids == ["persisted-todo"]
    assert result.status == "success"
    store.close()


@pytest.mark.asyncio
async def test_simultaneous_resume_claims_each_operation_once(tmp_path):
    path = tmp_path / "agent.sqlite3"
    changes = approved_meeting()
    client = ResumeClient(delay=0.03)
    store_one = Ledger(path)
    store_two = Ledger(path)
    ledger_one = SqliteMutationLedger(
        store_one, owner="owner-1", thread_id="thread-1", change_set_id=changes.id,
    )
    ledger_two = SqliteMutationLedger(
        store_two, owner="owner-1", thread_id="thread-1", change_set_id=changes.id,
    )

    await asyncio.gather(
        execute_changes(changes, client, ledger_one),
        execute_changes(changes, client, ledger_two),
    )

    assert client.create_count == 1
    assert client.placed_ids == ["created-1"]
    store_one.close()
    store_two.close()
