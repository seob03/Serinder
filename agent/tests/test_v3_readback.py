from contextlib import closing
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta

import pytest

from serinder_agent.v3.execution import ExecutionStep
from serinder_agent.v3.journal import MutationJournal, payload_fingerprint
from serinder_agent.v3 import mutations


IDENTITY = ("owner-hash", "thread-1", "run-1", "action-1")
COOKIE = "SESSION=test-cookie-never-store"
TODO = {
    "id": "todo-1", "type": "PERSONAL_TODO", "title": "과제", "subject": "수학",
    "originalStartsAt": "2026-09-30T00:00:00+09:00", "allDay": True,
    "startsAt": "2026-09-30T00:00:00+09:00", "endsAt": None,
    "plannedStartAt": None, "plannedEndAt": None, "scheduledDate": None,
    "completed": False, "inLibrary": False,
}


def step(operation="update", **args):
    schedule = operation in {"place", "move", "resize", "remove"}
    defaults = {} if operation == "create" else {"todoId" if schedule else "itemId": "todo-1"}
    return ExecutionStep(id="step-1", tool="schedule_mutation" if schedule else "todo_mutation",
                    operation=operation, args=defaults | args, requiresApproval=True)


def approval_for(action, before):
    return {"fingerprint": payload_fingerprint({
        "tool": action.tool.value, "operation": action.operation.value,
        "args": action.args, "before": before,
    })}


class MemoryClient:
    """Small stateful backend: writes and independent reads may disagree."""

    def __init__(self, items=None, *, envelope=True):
        self.items = deepcopy([TODO] if items is None else items)
        self.envelope = envelope
        self.events = []
        self.writes = []
        self.after_write = None
        self.write_error = None
        self.read_error = False
        self.planner_error = False
        self.response_override = None
        self.planner_override = None
        self.planner_extra = []
        self.planner_ranges = []
        self.on_write = None

    async def get_todo_candidates(self, cookie):
        self.events.append("todos")
        if self.read_error:
            raise RuntimeError(COOKIE)
        items = deepcopy(self.items)
        return {"items": items} if self.envelope else items

    async def get_planner_items(self, cookie, planner_range, include_completed=True):
        self.events.append("planner")
        self.planner_ranges.append((planner_range.start.isoformat(), planner_range.end.isoformat()))
        if self.planner_error:
            raise RuntimeError(COOKIE)
        if self.planner_override is not None:
            return deepcopy(self.planner_override)
        return {
            "scheduled": deepcopy([item for item in self.items if item.get("scheduledDate")] + self.planner_extra),
            "library": deepcopy([item for item in self.items if not item.get("scheduledDate")]),
        }

    def _written(self, operation, target, payload, response):
        self.events.append(operation)
        self.writes.append((operation, target, deepcopy(payload)))
        if self.on_write:
            self.on_write()
        if self.after_write:
            self.after_write(self)
        if self.write_error:
            raise self.write_error
        return deepcopy(self.response_override if self.response_override is not None else response)

    async def create_todo(self, cookie, payload):
        item = {"id": "created-1", "type": "PERSONAL_TODO", "title": payload["title"],
                "dueAt": payload.get("dueDate"), "inLibrary": not bool(payload.get("dueDate")),
                "startsAt": None, "endsAt": payload.get("endsAt"), "completed": False}
        item.update({key: value for key, value in payload.items() if key != "dueDate"})
        self.items.append(item)
        return self._written("create", item["id"], payload, item)

    async def update_todo(self, cookie, todo_id, payload):
        item = next(item for item in self.items if item["id"] == todo_id)
        for key, value in payload.items():
            item["dueAt" if key == "dueDate" else key] = value
        return self._written("update", todo_id, payload, item)

    async def delete_todo(self, cookie, todo_id):
        self.items = [item for item in self.items if item["id"] != todo_id]
        return self._written("delete", todo_id, {}, {"id": todo_id, "deleted": True})

    async def mutate_schedule(self, cookie, todo_id, payload):
        item = next(item for item in self.items if item["id"] == todo_id)
        operation = payload["operation"]
        if operation == "remove":
            item.update(plannedStartAt=None, plannedEndAt=None, scheduledDate=None, folderId=None)
        elif payload.get("start"):
            start = datetime.fromisoformat(payload["start"].replace("Z", "+00:00"))
            item.update(plannedStartAt=start.isoformat(),
                        plannedEndAt=(start + timedelta(minutes=payload.get("duration") or 60)).isoformat(),
                        scheduledDate=start.date().isoformat())
        elif operation == "move":
            if item.get("plannedStartAt"):
                old_day = datetime.fromisoformat(item["scheduledDate"])
                days = datetime.fromisoformat(payload["date"]) - old_day
                for key in ("plannedStartAt", "plannedEndAt"):
                    item[key] = (datetime.fromisoformat(item[key]) + days).isoformat()
            item["scheduledDate"] = payload["date"]
        else:
            raise ValueError("real backend requires start")
        return self._written(operation, todo_id, payload, item)


@pytest.mark.asyncio
@pytest.mark.parametrize("envelope", [True, False])
async def test_prepare_reads_exact_target_and_normalizes_real_dto(envelope):
    from serinder_agent.v3.mutations import prepare_mutation

    client = MemoryClient(envelope=envelope)
    before = await prepare_mutation(client, COOKIE, step(title="새 제목"))

    assert before["target"]["id"] == "todo-1"
    assert before["target"]["dueAt"] == "2026-09-30"
    assert before["target"]["startsAt"] is None
    assert before["ids"] == ["todo-1"]
    assert client.writes == []


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["update", "delete", "place", "move", "resize", "remove"])
@pytest.mark.parametrize("identifier", [None, "missing"])
async def test_prepare_rejects_absent_or_wrong_target(operation, identifier):
    from serinder_agent.v3.mutations import prepare_mutation

    action = step(operation)
    action.args["itemId" if operation in {"update", "delete"} else "todoId"] = identifier
    client = MemoryClient()
    with pytest.raises(ValueError):
        await prepare_mutation(client, COOKIE, action)
    assert client.writes == []


@pytest.mark.asyncio
async def test_prepare_create_snapshots_ids_without_selecting_an_existing_target():
    from serinder_agent.v3.mutations import prepare_mutation

    before = await prepare_mutation(MemoryClient(), COOKIE, step("create", title="새 과제"))

    assert before == {"target": None, "ids": ["todo-1"]}


@pytest.mark.asyncio
@pytest.mark.parametrize('due,all_day', [('2026-09-30', True), ('2026-09-30T23:59:00+09:00', False)])
async def test_explicit_library_deadline_is_verified_from_persisted_original_instant(due, all_day):
    client = MemoryClient([TODO | {'inLibrary': True}])
    action = step(dueDate=due, allDay=all_day)
    before = await mutations.prepare_mutation(client, COOKIE, action)
    def actual_dto(client):
        item = client.items[0]
        value = item.pop('dueAt')
        item['originalStartsAt'] = value + 'T00:00:00+09:00' if len(value) == 10 else value
    client.after_write = actual_dto
    with closing(MutationJournal(':memory:')) as journal:
        result = await execute(client, action, journal, before)
    assert result['status'] == 'succeeded', result
    assert result['output']['todo']['dueAt'] == due
    assert result['output']['todo']['allDay'] is all_day
    assert result['output']['todo']['inLibrary'] is True


@pytest.mark.asyncio
@pytest.mark.parametrize('corruption', ['time', 'allDay', 'missing'])
async def test_deadline_readback_rejects_lost_time_or_changed_precision(corruption):
    client = MemoryClient([TODO | {'inLibrary': True}])
    action = step(dueDate='2026-09-30T23:59:00+09:00', allDay=False)
    before = await mutations.prepare_mutation(client, COOKIE, action)
    def corrupt_dto(client):
        item = client.items[0]
        item['originalStartsAt'] = item.pop('dueAt')
        if corruption == 'time':
            item['originalStartsAt'] = '2026-09-30T00:00:00+09:00'
        elif corruption == 'allDay':
            item['allDay'] = True
        else:
            item.pop('originalStartsAt')
    client.after_write = corrupt_dto
    with closing(MutationJournal(':memory:')) as journal:
        result = await execute(client, action, journal, before)
    assert result['status'] == 'failed', result
    assert result['output']['todo']['dueAt'] is None
    assert result['output']['todo']['duePrecision'] is None
    assert result['output']['todo']['deadlineKnown'] is False


async def execute(client, action, journal, before, approval=None):
    return await mutations.execute_mutation(
        client, COOKIE, action, before=before, journal=journal,
        owner=IDENTITY[0], thread_id=IDENTITY[1], run_id=IDENTITY[2], action_id=IDENTITY[3],
        approval=approval if approval is not None else approval_for(action, before),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["approval", "args", "snapshot", "target", "deleted"])
async def test_stale_approval_or_changed_target_never_reserves_or_writes(change):
    client, action = MemoryClient(), step(title="새 제목")
    before = await mutations.prepare_mutation(client, COOKIE, action)
    approval = approval_for(action, before)
    if change == "approval":
        approval = {}
    elif change == "args":
        action.args["title"] = "승인하지 않은 제목"
    elif change == "snapshot":
        before["target"]["title"] = "변조"
    elif change == "target":
        client.items[0]["title"] = "외부 변경"
    else:
        client.items.clear()

    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before, approval)
        assert result["status"] == "stale"
        assert journal.get(*IDENTITY) is None
    assert client.writes == []


@pytest.mark.asyncio
async def test_update_checks_semantics_not_transport_noise_and_replays_without_writing():
    client, action = MemoryClient(), step(title="새 제목", dueDate="2026-10-01")
    before = await mutations.prepare_mutation(client, COOKIE, action)
    client.items[0]["updatedAt"] = "unrelated transport noise"
    client.items[0]["originalStartsAt"] = "2026-09-29T15:00:00Z"
    with closing(MutationJournal(":memory:")) as journal:
        client.on_write = lambda: _assert_reserved(journal)
        result = await execute(client, action, journal, before)
        assert result["status"] == "succeeded"
        assert result["output"]["status"] == "updated"
        assert result["output"]["todo"]["title"] == "새 제목"
        assert result["output"]["todo"]["dueAt"] == "2026-10-01"
        assert await execute(client, action, journal, before) == result
        assert journal.get(*IDENTITY)["result"] == result
    assert [write[0] for write in client.writes] == ["update"]
    assert client.events == ["todos", "todos", "update", "todos"]


def _assert_reserved(journal):
    assert journal.get(*IDENTITY)["status"] == "reserved"


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["dispatch", "readback", "missing", "wrong_fields", "wrong_id", "no_id"])
async def test_uncertain_or_wrong_writes_are_recorded_and_never_repeated(failure):
    client, action = MemoryClient(), step(title="새 제목")
    before = await mutations.prepare_mutation(client, COOKIE, action)
    if failure == "dispatch":
        client.write_error = TimeoutError(COOKIE)
    elif failure == "readback":
        client.after_write = lambda client: setattr(client, "read_error", True)
    elif failure == "missing":
        client.after_write = lambda client: client.items.clear()
    elif failure == "wrong_fields":
        client.after_write = lambda client: client.items[0].update(title="저장 오류")
    else:
        client.response_override = {"id": "wrong-id"} if failure == "wrong_id" else {}

    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before)
        expected = "failed" if failure in {"wrong_fields", "wrong_id"} else "unknown"
        assert result["status"] == expected
        assert journal.get(*IDENTITY)["status"] == expected
        assert COOKIE not in str(journal.get(*IDENTITY))
        assert await execute(client, action, journal, before) == result
    assert len(client.writes) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["create", "delete"])
async def test_create_uses_new_returned_id_and_delete_requires_before_and_after(operation):
    client = MemoryClient()
    action = step(operation, **({"title": "새 과제", "dueDate": "2026-10-01"} if operation == "create" else {}))
    before = await mutations.prepare_mutation(client, COOKIE, action)
    if operation == "create":
        client.items.append(TODO | {"id": "unrelated-new-todo"})
    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before)
        assert result["status"] == "succeeded"
        if operation == "create":
            assert result["output"]["todo"]["id"] == "created-1"
            assert result["output"]["status"] == "created"
        else:
            assert result["output"]["deletedTodoId"] == "todo-1"
            assert result["output"]["status"] == "deleted"


@pytest.mark.asyncio
async def test_create_does_not_accept_a_preexisting_id_or_infer_success_by_title():
    client, action = MemoryClient(), step("create", title="과제")
    before = await mutations.prepare_mutation(client, COOKIE, action)
    client.response_override = {"id": "todo-1"}
    with closing(MutationJournal(":memory:")) as journal:
        assert (await execute(client, action, journal, before))["status"] == "failed"


@pytest.mark.asyncio
async def test_delete_that_leaves_target_present_is_failed():
    client, action = MemoryClient(), step("delete")
    before = await mutations.prepare_mutation(client, COOKIE, action)
    client.after_write = lambda client: client.items.append(deepcopy(TODO))
    with closing(MutationJournal(":memory:")) as journal:
        assert (await execute(client, action, journal, before))["status"] == "failed"


def scheduled_todo():
    return TODO | {"plannedStartAt": "2026-09-17T10:00:00+09:00",
                   "plannedEndAt": "2026-09-17T11:00:00+09:00", "scheduledDate": "2026-09-17"}


@pytest.mark.asyncio
@pytest.mark.parametrize("operation,args,expected_start,expected_end,expected_date", [
    ("place", {"start": "2026-09-18T14:00:00+09:00", "date": "2026-09-18", "duration": 90},
     "2026-09-18T14:00:00+09:00", "2026-09-18T15:30:00+09:00", "2026-09-18"),
    ("move", {"start": "2026-09-19T09:00:00+09:00", "duration": 30},
     "2026-09-19T09:00:00+09:00", "2026-09-19T09:30:00+09:00", "2026-09-19"),
    ("resize", {"duration": 120}, "2026-09-17T10:00:00+09:00", "2026-09-17T12:00:00+09:00", "2026-09-17"),
    ("remove", {}, None, None, None),
])
async def test_schedule_reads_actual_planner_interval_and_preserves_todo(operation, args, expected_start, expected_end, expected_date):
    client = MemoryClient([TODO if operation == "place" else scheduled_todo()])
    action = step(operation, **args)
    original_args = deepcopy(action.args)
    before = await mutations.prepare_mutation(client, COOKIE, action)
    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before)
        assert result["status"] == "succeeded"
    todo = result["output"]["todo"]
    assert todo["startsAt"] == expected_start
    assert todo["endsAt"] == expected_end
    assert todo["scheduledDate"] == expected_date
    assert todo["dueAt"] == "2026-09-30"
    assert todo["title"] == "과제"
    assert "planner" in client.events
    assert action.args == original_args
    if operation == "resize":
        assert client.writes[0][2]["start"] == "2026-09-17T10:00:00+09:00"


@pytest.mark.asyncio
async def test_date_only_move_does_not_invent_a_start():
    client, action = MemoryClient(), step("move", date="2026-09-20")
    before = await mutations.prepare_mutation(client, COOKIE, action)
    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before)
        assert result["status"] == "succeeded"
    assert result["output"]["todo"]["scheduledDate"] == "2026-09-20"
    assert result["output"]["todo"]["startsAt"] is None
    assert not client.writes[0][2].get("start")


@pytest.mark.asyncio
@pytest.mark.parametrize("corruption", ["start", "duration", "due", "title", "date", "planner", "planner_error"])
async def test_schedule_cannot_succeed_if_actual_saved_state_or_planner_disagrees(corruption):
    client, action = MemoryClient(), step("place", start="2026-09-18T14:00:00+09:00", duration=60)
    before = await mutations.prepare_mutation(client, COOKIE, action)

    def corrupt(client):
        if corruption == "planner":
            client.planner_override = {"scheduled": [scheduled_todo()], "library": []}
        elif corruption == "planner_error":
            client.planner_error = True
        else:
            field, value = {
                "start": ("plannedStartAt", "2026-09-18T15:00:00+09:00"),
                "duration": ("plannedEndAt", "2026-09-18T16:00:00+09:00"),
                "due": ("originalStartsAt", "2026-10-01T00:00:00+09:00"),
                "title": ("title", "손상된 제목"), "date": ("scheduledDate", "2026-09-19"),
            }[corruption]
            client.items[0][field] = value

    client.after_write = corrupt
    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before)
        assert result["status"] == ("unknown" if corruption == "planner_error" else "failed")


@pytest.mark.asyncio
async def test_changed_payload_cannot_rebind_an_existing_journal_action():
    client, action = MemoryClient(), step(title="첫 제목")
    before = await mutations.prepare_mutation(client, COOKIE, action)
    with closing(MutationJournal(":memory:")) as journal:
        first = await execute(client, action, journal, before)
        new_before = await mutations.prepare_mutation(client, COOKIE, step(title="두 번째 제목"))
        result = await execute(client, step(title="두 번째 제목"), journal, new_before)
        assert result["status"] == "stale"
        assert journal.get(*IDENTITY)["result"] == first
    assert len(client.writes) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("field,args", [
    ("subject", {"subject": "물리"}),
    ("endsAt", {"endsAt": "2026-10-01T01:00:00+09:00"}),
])
async def test_update_verifies_original_todo_fields_in_calendar_dto(field, args):
    client, action = MemoryClient(), step(**args)
    before = await mutations.prepare_mutation(client, COOKIE, action)
    if field == "subject":
        def actual_dto(client):
            client.items[0]["courseName"] = client.items[0].pop("subject")
        client.after_write = actual_dto
    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before)
        assert result["status"] == "succeeded"


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["remove", "place"])
async def test_schedule_preserves_deadline_provenance_when_library_flag_changes(operation):
    original = scheduled_todo() if operation == "remove" else TODO | {"inLibrary": True}
    client = MemoryClient([original])
    action = step(operation, **({"start": "2026-09-18T14:00:00+09:00"} if operation == "place" else {}))
    before = await mutations.prepare_mutation(client, COOKIE, action)
    client.after_write = lambda client: client.items[0].update(inLibrary=operation == "remove")
    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before)
        assert result["status"] == "succeeded"
        assert result["output"]["todo"]["dueAt"] == before["target"]["dueAt"]


@pytest.mark.asyncio
async def test_schedule_cannot_silently_change_original_todo_end():
    client, action = MemoryClient(), step("place", start="2026-09-18T14:00:00+09:00")
    before = await mutations.prepare_mutation(client, COOKIE, action)
    client.after_write = lambda client: client.items[0].update(endsAt="2026-10-01T10:00:00+09:00")
    with closing(MutationJournal(":memory:")) as journal:
        assert (await execute(client, action, journal, before))["status"] == "failed"


@pytest.mark.asyncio
async def test_cancellation_after_dispatch_records_unknown_and_keeps_cancellation():
    client, action = MemoryClient(), step(title="새 제목")
    before = await mutations.prepare_mutation(client, COOKIE, action)
    client.write_error = asyncio.CancelledError()
    with closing(MutationJournal(":memory:")) as journal:
        with pytest.raises(asyncio.CancelledError):
            await execute(client, action, journal, before)
        assert journal.get(*IDENTITY)["status"] == "unknown"
        assert (await execute(client, action, journal, before))["status"] == "unknown"
    assert len(client.writes) == 1


@pytest.mark.asyncio
async def test_fixture_schedule_without_date_field_uses_actual_start_day():
    client = MemoryClient([{
        "id": "todo-1", "type": "TODO", "title": "과제", "dueAt": "2026-09-30",
        "startsAt": None, "endsAt": None, "inLibrary": True,
    }])
    action = step("move", start="2026-09-09T14:00:00+09:00", duration=30)
    before = await mutations.prepare_mutation(client, COOKIE, action)

    def fixture_shape(client):
        item = client.items[0]
        item["startsAt"] = item.pop("plannedStartAt")
        item["endsAt"] = item.pop("plannedEndAt")
        item.pop("scheduledDate")
        item["inLibrary"] = False

    client.after_write = fixture_shape
    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before)
        assert result["status"] == "succeeded", result


@pytest.mark.asyncio
@pytest.mark.parametrize("corruption", ["schedule", "folder", "unknown_due"])
async def test_title_update_preserves_unrequested_fields_even_when_deadline_is_unknown(corruption):
    original = scheduled_todo() if corruption != "unknown_due" else TODO | {"inLibrary": True}
    client, action = MemoryClient([original]), step(title="새 제목")
    before = await mutations.prepare_mutation(client, COOKIE, action)
    field, value = {
        "schedule": ("plannedStartAt", "2026-09-17T11:00:00+09:00"),
        "folder": ("folderId", "unapproved-folder"),
        "unknown_due": ("originalStartsAt", "2026-10-01T00:00:00+09:00"),
    }[corruption]
    client.after_write = lambda client: client.items[0].update({field: value})
    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before)
        assert result["status"] == "failed"


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [{"folderId": "requested-folder"}, {"displayOrder": 7}])
async def test_schedule_detects_ignored_explicit_placement_fields(args):
    client, action = MemoryClient(), step("move", date="2026-09-20", **args)
    before = await mutations.prepare_mutation(client, COOKIE, action)
    with closing(MutationJournal(":memory:")) as journal:
        assert (await execute(client, action, journal, before))["status"] == "failed"


def occupying_item(kind="IMPORTED_EVENT", identifier="other-item"):
    return {
        "id": identifier, "type": kind, "title": "이미 승인에 포함된 일정",
        "startsAt": "2026-09-18T14:00:00+09:00", "endsAt": "2026-09-18T15:00:00+09:00",
        "scheduledDate": "2026-09-18", "allDay": False, "completed": False,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("operation,args,start,end", [
    ("place", {"start": "2026-09-18T23:30:00+09:00", "duration": 90}, "2026-09-18", "2026-09-20"),
    ("move", {"date": "2026-09-20"}, "2026-09-17", "2026-09-21"),
    ("resize", {"duration": 120}, "2026-09-17", "2026-09-18"),
    ("remove", {}, "2026-09-17", "2026-09-18"),
])
async def test_schedule_approval_binds_planner_range_for_requested_and_old_schedule(operation, args, start, end):
    client = MemoryClient([TODO if operation == "place" else scheduled_todo()])
    before = await mutations.prepare_mutation(client, COOKIE, step(operation, **args))

    assert client.planner_ranges == [(start + "T00:00:00+09:00", end + "T00:00:00+09:00")]
    assert before["planner"]["from"] == start + "T00:00:00+09:00"
    assert before["planner"]["to"] == end + "T00:00:00+09:00"
    assert client.writes == []


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["PERSONAL_TODO", "IMPORTED_EVENT"])
@pytest.mark.parametrize("change", ["added", "removed", "moved"])
async def test_changed_other_planner_item_is_stale_before_reservation(kind, change):
    client, action = MemoryClient(), step("place", start="2026-09-18T14:00:00+09:00", duration=60)
    other = occupying_item(kind)
    if change != "added":
        client.planner_extra = [other]
    before = await mutations.prepare_mutation(client, COOKIE, action)
    if change == "added":
        client.planner_extra.append(other)
    elif change == "removed":
        client.planner_extra.clear()
    else:
        other["endsAt"] = "2026-09-18T16:00:00+09:00"

    with closing(MutationJournal(":memory:")) as journal:
        result = await execute(client, action, journal, before)
        assert result["status"] == "stale", result
        assert journal.get(*IDENTITY) is None
    assert client.writes == []


@pytest.mark.asyncio
async def test_planner_snapshot_is_canonical_order_independent_and_does_not_prohibit_approved_overlaps():
    client, action = MemoryClient(), step("place", start="2026-09-18T14:00:00+09:00", duration=60)
    # Real imported-event DTOs carry null planned* fields; their display interval
    # still occupies time and must not disappear through Todo normalization.
    event = occupying_item() | {"plannedStartAt": None, "plannedEndAt": None}
    todo = occupying_item("PERSONAL_TODO", "other-todo")
    client.planner_extra = [event, todo]
    before = await mutations.prepare_mutation(client, COOKIE, action)
    approval = approval_for(action, before)
    for item in client.planner_extra:
        item.update(startsAt="2026-09-18T05:00:00Z", endsAt="2026-09-18T06:00:00Z",
                    raw={"arbitrary": "changed"}, updatedAt="transport-only-change")
    client.planner_extra.reverse()
    refreshed = await mutations.prepare_mutation(client, COOKIE, action)

    assert approval_for(action, refreshed) == approval
    imported = next(item for item in before["planner"]["scheduled"] if item["type"] == "IMPORTED_EVENT")
    assert imported["startsAt"] == "2026-09-18T14:00:00+09:00"
    assert imported["endsAt"] == "2026-09-18T15:00:00+09:00"
    with closing(MutationJournal(":memory:")) as journal:
        assert (await execute(client, action, journal, before, approval))["status"] == "succeeded"
    assert len(client.writes) == 1


@pytest.mark.asyncio
async def test_unrelated_library_or_out_of_range_planner_changes_do_not_invalidate_approval():
    client, action = MemoryClient(), step("place", start="2026-09-18T14:00:00+09:00", duration=60)
    before = await mutations.prepare_mutation(client, COOKIE, action)
    client.items.append(TODO | {"id": "unrelated-library-todo", "inLibrary": True})
    client.planner_extra.append(occupying_item() | {
        "startsAt": "2026-10-01T14:00:00+09:00", "endsAt": "2026-10-01T15:00:00+09:00",
        "scheduledDate": "2026-10-01",
    })
    refreshed = await mutations.prepare_mutation(client, COOKIE, action)

    assert refreshed["planner"] == before["planner"]
    with closing(MutationJournal(":memory:")) as journal:
        assert (await execute(client, action, journal, before))["status"] == "succeeded"


@pytest.mark.asyncio
async def test_planner_read_failure_before_dispatch_leaves_no_reservation():
    client, action = MemoryClient(), step("place", start="2026-09-18T14:00:00+09:00", duration=60)
    before = await mutations.prepare_mutation(client, COOKIE, action)
    client.planner_error = True

    with closing(MutationJournal(":memory:")) as journal:
        assert (await execute(client, action, journal, before))["status"] == "unknown"
        assert journal.get(*IDENTITY) is None
    assert client.writes == []
