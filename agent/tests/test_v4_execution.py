from __future__ import annotations

from datetime import datetime

import pytest

from serinder_agent.backend_client import BackendError
from serinder_agent.v4.approval import Approval, approve
from serinder_agent.v4.changes import TodoUpdateOperation, prepare_changes
from serinder_agent.v4.executor import ExecutionResult, MutationLedger, execute_changes
from serinder_agent.v4.models import ClearScheduleRequest, CreateTodoRequest, UpdateTodoRequest
from serinder_agent.v4.presenter import present_execution
from serinder_agent.v4.verification import OperationOutcome, VerifiedItem, verify_operation
from serinder_agent.v4.workflows import Candidate, WorkflowContext


NOW = datetime.fromisoformat("2026-09-21T12:00:00+09:00")
OWNER = "owner-1"


class ExecutionClient:
    def __init__(
        self,
        *,
        place_fails: bool = False,
        lose_create_response: bool = False,
        initial: dict[str, dict] | None = None,
    ):
        self.place_fails = place_fails
        self.lose_create_response = lose_create_response
        self.todos = initial or {}
        self.create_count = 0
        self.update_count = 0
        self.delete_count = 0
        self.schedule_count = 0
        self.schedule_payloads: list[dict] = []

    async def create_todo(self, payload):
        self.create_count += 1
        item_id = f"created-{self.create_count}"
        item = {
            "id": item_id,
            "title": payload["title"],
            "courseName": payload.get("subject"),
            "scheduledDate": payload.get("originalDate"),
            "plannedStartAt": None,
            "plannedEndAt": None,
            "inLibrary": payload.get("originalDate") is None,
            "completed": False,
        }
        self.todos[item_id] = item
        if self.lose_create_response:
            raise TimeoutError("response lost after commit")
        return dict(item)

    async def update_todo(self, todo_id, payload):
        self.update_count += 1
        item = self.todos[todo_id]
        mapping = {
            "title": "title",
            "subject": "courseName",
            "date": "scheduledDate",
            "completed": "completed",
        }
        for source, target in mapping.items():
            if source in payload:
                item[target] = payload[source]
        return dict(item)

    async def delete_todo(self, todo_id):
        self.delete_count += 1
        self.todos.pop(todo_id, None)
        return {"id": todo_id, "deleted": True}

    async def mutate_schedule(self, todo_id, payload):
        self.schedule_count += 1
        self.schedule_payloads.append(dict(payload))
        if self.place_fails:
            raise BackendError("BACKEND_ERROR", "placement failed", 500)
        item = self.todos[todo_id]
        if payload["operation"] == "set_time":
            item["plannedStartAt"] = payload["start"]
            item["plannedEndAt"] = payload["end"]
            item["scheduledDate"] = payload["start"][:10]
            item["inLibrary"] = False
        elif payload["operation"] == "clear_time":
            item["plannedStartAt"] = None
            item["plannedEndAt"] = None
            item["inLibrary"] = False
        elif payload["operation"] == "move_to_library":
            item["plannedStartAt"] = None
            item["plannedEndAt"] = None
            item["scheduledDate"] = None
            item["inLibrary"] = True
        return dict(item)

    async def get_todo(self, todo_id):
        item = self.todos.get(todo_id)
        return dict(item) if item is not None else None


@pytest.fixture
def context() -> WorkflowContext:
    return WorkflowContext(reference_now=NOW, timezone="Asia/Seoul")


@pytest.fixture
def meeting_changes(context):
    request = CreateTodoRequest(
        request_id="meeting-request",
        status="ready",
        kind="create_todo",
        reference_now=NOW,
        inputs={
            "title": "미팅",
            "timing": {
                "kind": "scheduled",
                "date": "2026-09-22",
                "start": "10:00",
            },
        },
    )
    return prepare_changes(request, context)


def approved(change_set, *, owner: str = OWNER):
    decision = approve(
        change_set,
        Approval(
            change_set_id=change_set.id,
            request_revision=change_set.request_revision,
            change_set_revision=change_set.revision,
            digest=change_set.approval_digest,
            owner=owner,
        ),
        owner,
    )
    assert decision.status == "approved"
    return decision.change_set


def test_one_approval_covers_create_and_schedule(meeting_changes):
    decision = approve(
        meeting_changes,
        Approval(
            change_set_id=meeting_changes.id,
            request_revision=meeting_changes.request_revision,
            change_set_revision=meeting_changes.revision,
            digest=meeting_changes.approval_digest,
            owner=OWNER,
        ),
        OWNER,
    )

    assert decision.status == "approved"
    assert decision.change_set.status == "approved"
    assert len(decision.change_set.operations) == 2


def test_stale_revision_and_wrong_owner_are_rejected(meeting_changes):
    stale = Approval(
        change_set_id=meeting_changes.id,
        request_revision=meeting_changes.request_revision,
        change_set_revision=meeting_changes.revision + 1,
        digest=meeting_changes.approval_digest,
        owner=OWNER,
    )
    wrong_owner = stale.model_copy(update={
        "change_set_revision": meeting_changes.revision,
        "owner": "other-owner",
    })

    assert approve(meeting_changes, stale, OWNER).status == "rejected"
    assert approve(meeting_changes, wrong_owner, OWNER).status == "rejected"


@pytest.mark.asyncio
async def test_approved_changeset_mutation_is_rejected_before_write(meeting_changes):
    approved_meeting = approved(meeting_changes)
    approved_meeting.operations[0].title = "승인하지 않은 제목"
    client = ExecutionClient()

    result = await execute_changes(approved_meeting, client, MutationLedger())

    assert result.status == "failed"
    assert result.error_code == "APPROVAL_INVALID"
    assert client.create_count == 0


@pytest.mark.asyncio
async def test_placement_failure_does_not_recreate_todo(meeting_changes):
    approved_meeting = approved(meeting_changes)
    client = ExecutionClient(place_fails=True)
    ledger = MutationLedger()

    result = await execute_changes(approved_meeting, client, ledger)
    repeated = await execute_changes(approved_meeting, client, ledger)

    assert result.status == "partial"
    assert repeated.status == "partial"
    assert client.create_count == 1
    assert client.schedule_count == 1
    assert ledger.operation("create").saved_id is not None


@pytest.mark.asyncio
async def test_unknown_create_is_not_retried_and_blocks_placement(meeting_changes):
    approved_meeting = approved(meeting_changes)
    client = ExecutionClient(lose_create_response=True)
    ledger = MutationLedger()

    first = await execute_changes(approved_meeting, client, ledger)
    second = await execute_changes(approved_meeting, client, ledger)

    assert first.status == "unknown"
    assert second.status == "unknown"
    assert client.create_count == 1
    assert client.schedule_count == 0
    assert ledger.operation("create").status == "unknown"


@pytest.mark.asyncio
async def test_target_change_requires_reapproval_before_write(context):
    candidate = Candidate(
        selection_token="candidate-1",
        backend_id="todo-1",
        title="과제 복습",
        placement_date="2026-09-23",
        course_name="자료구조",
    )
    prepared_context = context.model_copy(update={"candidates": [candidate]})
    request = UpdateTodoRequest(
        request_id="update-request",
        status="ready",
        kind="update_todo",
        reference_now=NOW,
        inputs={"target_query": "과제 복습", "completed": True},
    )
    change_set = approved(prepare_changes(request, prepared_context))
    client = ExecutionClient(initial={
        "todo-1": {
            "id": "todo-1",
            "title": "서버에서 바뀐 제목",
            "scheduledDate": "2026-09-23",
            "courseName": "자료구조",
            "plannedStartAt": None,
            "plannedEndAt": None,
            "completed": False,
        },
    })
    ledger = MutationLedger(candidates=[candidate])

    result = await execute_changes(change_set, client, ledger)

    assert result.status == "reapproval_required"
    assert client.update_count == 0


@pytest.mark.asyncio
async def test_same_unscheduled_todo_does_not_require_reapproval(context):
    candidate = Candidate(
        selection_token="candidate-1",
        backend_id="todo-1",
        title="장보기",
        due_date="2026-09-23",
        placement_date=None,
        course_name="미분류•기타",
    )
    prepared_context = context.model_copy(update={"candidates": [candidate]})
    request = UpdateTodoRequest(
        request_id="update-unscheduled",
        status="ready",
        kind="update_todo",
        reference_now=NOW,
        inputs={"target_query": "장보기", "title": "주말 장보기"},
    )
    change_set = approved(prepare_changes(request, prepared_context))
    client = ExecutionClient(initial={
        "todo-1": {
            "id": "todo-1",
            "title": "장보기",
            "originalStartsAt": "2026-09-22T15:00:00Z",
            "scheduledDate": None,
            "courseName": "미분류•기타",
            "plannedStartAt": None,
            "plannedEndAt": None,
            "completed": False,
            "inLibrary": True,
        },
    })

    result = await execute_changes(
        change_set,
        client,
        MutationLedger(candidates=[candidate]),
    )

    assert result.status == "success"
    assert client.update_count == 1


@pytest.mark.asyncio
async def test_due_date_verification_uses_original_start_in_seoul_date():
    operation = TodoUpdateOperation(
        id="update",
        target={"candidate_ref": "candidate-1"},
        title="주말 장보기",
        due_date="2026-09-25",
    )
    client = ExecutionClient(initial={
        "todo-1": {
            "id": "todo-1",
            "title": "주말 장보기",
            "originalStartsAt": "2026-09-24T15:00:00Z",
            "scheduledDate": "2026-09-23",
            "courseName": None,
            "plannedStartAt": None,
            "plannedEndAt": None,
            "completed": False,
            "inLibrary": False,
        },
    })

    outcome = await verify_operation(operation, "todo-1", client)

    assert outcome.status == "success"
    assert outcome.verified_fields == ["title", "due_date"]
    assert outcome.mismatched_fields == []


@pytest.mark.asyncio
async def test_update_verification_reports_field_level_partial_result():
    operation = TodoUpdateOperation(
        id="update",
        target={"candidate_ref": "candidate-1"},
        title="주말 장보기",
        due_date="2026-09-25",
    )
    client = ExecutionClient(initial={
        "todo-1": {
            "id": "todo-1",
            "title": "주말 장보기",
            "originalStartsAt": "2026-09-23T00:00:00+09:00",
            "scheduledDate": None,
            "courseName": None,
            "plannedStartAt": None,
            "plannedEndAt": None,
            "completed": False,
            "inLibrary": True,
        },
    })

    outcome = await verify_operation(operation, "todo-1", client)

    assert outcome.status == "failed"
    assert outcome.verified_fields == ["title"]
    assert outcome.mismatched_fields == ["due_date"]


def test_partial_verification_tells_user_which_fields_were_saved():
    response = present_execution(
        ExecutionResult(
            status="partial",
            outcomes=[OperationOutcome(
                operation_id="update",
                status="failed",
                error_code="READBACK_MISMATCH",
                verified_fields=["title"],
                mismatched_fields=["due_date"],
            )],
        ),
        request_kind="update_todo",
        timezone_name="Asia/Seoul",
    )

    assert response.status == "failed"
    assert response.message == (
        "제목은 저장됐지만 마감일은 확인하지 못했어요. "
        "저장된 변경은 다시 실행하지 않아요."
    )


def test_deadline_update_result_shows_due_date_not_stale_placement_date():
    response = present_execution(
        ExecutionResult(
            status="success",
            outcomes=[OperationOutcome(
                operation_id="update",
                status="success",
                verified_fields=["due_date"],
                item=VerifiedItem(
                    saved_ref="todo-1",
                    title="보고서 제출",
                    due_date="2026-09-25",
                    placement_date="2026-09-23",
                ),
            )],
            items=[VerifiedItem(
                saved_ref="todo-1",
                title="보고서 제출",
                due_date="2026-09-25",
                placement_date="2026-09-23",
            )],
        ),
        request_kind="update_todo",
        timezone_name="Asia/Seoul",
    )

    assert response.sections[0].items[0].date == "2026-09-25"
    assert response.sections[0].items[0].date_label == "마감일"


@pytest.mark.asyncio
async def test_time_only_clear_and_library_move_are_distinct(context):
    candidate = Candidate(
        selection_token="candidate-1",
        backend_id="todo-1",
        title="집중 작업",
        placement_date="2026-09-22",
        planned_start="2026-09-22T10:00:00+09:00",
        planned_end="2026-09-22T11:00:00+09:00",
    )
    prepared_context = context.model_copy(update={"candidates": [candidate]})
    initial = {
        "todo-1": {
            "id": "todo-1",
            "title": "집중 작업",
            "scheduledDate": "2026-09-22",
            "courseName": None,
            "plannedStartAt": "2026-09-22T10:00:00+09:00",
            "plannedEndAt": "2026-09-22T11:00:00+09:00",
            "completed": False,
            "inLibrary": False,
        },
    }

    async def run(mode):
        request = ClearScheduleRequest(
            request_id=f"clear-{mode}",
            status="ready",
            kind="clear_schedule",
            reference_now=NOW,
            inputs={"target_query": "집중 작업", "mode": mode},
        )
        changes = approved(prepare_changes(request, prepared_context))
        client = ExecutionClient(initial={key: dict(value) for key, value in initial.items()})
        result = await execute_changes(
            changes,
            client,
            MutationLedger(candidates=[candidate]),
        )
        return result, client

    time_result, time_client = await run("time_only")
    library_result, library_client = await run("move_to_library")

    assert time_result.status == "success"
    assert library_result.status == "success"
    assert time_client.schedule_payloads[0]["operation"] == "clear_time"
    assert library_client.schedule_payloads[0]["operation"] == "move_to_library"
    assert time_client.todos["todo-1"]["scheduledDate"] == "2026-09-22"
    assert library_client.todos["todo-1"]["scheduledDate"] is None


@pytest.mark.asyncio
async def test_readback_produces_one_composite_result_for_meeting(meeting_changes):
    client = ExecutionClient()
    ledger = MutationLedger()

    result = await execute_changes(approved(meeting_changes), client, ledger)

    assert result.status == "success"
    assert [outcome.status for outcome in result.outcomes] == ["success", "success"]
    assert len(result.items) == 1
    assert result.items[0].title == "미팅"
    assert result.items[0].planned_start == "2026-09-22T10:00:00+09:00"


@pytest.mark.asyncio
async def test_verify_schedule_detects_mismatched_readback(meeting_changes):
    operation = meeting_changes.operations[1]
    client = ExecutionClient(initial={
        "todo-1": {
            "id": "todo-1",
            "title": "미팅",
            "scheduledDate": "2026-09-22",
            "plannedStartAt": "2026-09-22T12:00:00+09:00",
            "plannedEndAt": "2026-09-22T13:00:00+09:00",
            "inLibrary": False,
        },
    })

    outcome = await verify_operation(operation, "todo-1", client)

    assert outcome.status == "failed"
    assert outcome.error_code == "READBACK_MISMATCH"
