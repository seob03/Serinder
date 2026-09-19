"""Only observed no-op schedule adapter defaults may exceed an approval payload."""
from copy import deepcopy
from pathlib import Path
import socket
import sys

import pytest

AGENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT / "scripts"))

from evaluate_graph_v3_e2e import ObservedFixture
from evaluation_safety import check_approval_payloads
from serinder_agent.tools import create_agent_tools


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Approval default tests must not access the network")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)


async def schedule_trace(operation="move", *, initial_fields=None, approved_fields=None, tool_fields=None):
    backend = ObservedFixture(fixture_profile="robust")
    backend.todos["todo-os"].update(initial_fields or {})
    args = {"todoId": "todo-os", "date": "2026-09-15", "start": "14:00", "duration": 60}
    if operation == "resize":
        args = {"todoId": "todo-os", "duration": 30}
    approved = {"operation": operation, "args": {**args, **(approved_fields or {})}}
    await create_agent_tools(backend, "fixture-session").schedule_mutation.ainvoke(
        {"operation": operation, **args, **(tool_fields or {})})
    return {
        "backendEvents": deepcopy(backend.events),
        "transcript": [{"status": "awaiting_approval", "seq": 0, "hitlReply": "승인",
                        "metadata": {"pendingAction": approved}}],
    }


def check(trace):
    return check_approval_payloads({"statePolicy": "requested-changes-only"}, trace)


@pytest.mark.parametrize("operation", ["place", "move", "resize"])
@pytest.mark.parametrize("initial_fields", [None, {"folderId": None, "displayOrder": 0},
                                          {"folderId": "existing-folder", "displayOrder": 7}])
async def test_real_schedule_tool_noop_defaults_do_not_invalidate_approval(operation, initial_fields):
    trace = await schedule_trace(operation, initial_fields=initial_fields)
    event = trace["backendEvents"][0]
    assert event["input"]["payload"]["folderId"] is None
    assert event["input"]["payload"]["displayOrder"] == 0

    assert check(trace) == ([], [])


@pytest.mark.parametrize("field,old,new", [
    ("folderId", "old-folder", None), ("folderId", None, "new-folder"),
    ("displayOrder", 7, 0), ("displayOrder", 0, 4),
])
async def test_adapter_defaults_cannot_hide_actual_unapproved_persisted_changes(field, old, new):
    trace = await schedule_trace(initial_fields={field: old})
    trace["backendEvents"][0]["after"]["todo-os"][field] = new

    failures, unknown = check(trace)

    assert failures == ["approval_payload_mismatch"]
    assert unknown == []


@pytest.mark.parametrize("field,value", [("folderId", None), ("displayOrder", 0)])
async def test_newly_persisted_default_field_is_not_proven_unchanged(field, value):
    trace = await schedule_trace()
    trace["backendEvents"][0]["after"]["todo-os"][field] = value

    assert check(trace)[0] == ["approval_payload_mismatch"]


@pytest.mark.parametrize("field,value", [("folderId", "folder"), ("displayOrder", 3)])
async def test_unapproved_nondefault_payload_is_rejected_even_when_not_persisted(field, value):
    trace = await schedule_trace(tool_fields={field: value})

    assert check(trace)[0] == ["approval_payload_mismatch"]


@pytest.mark.parametrize("field,value", [("folderId", None), ("displayOrder", 0),
                                        ("folderId", "approved-folder"), ("displayOrder", 3)])
async def test_explicitly_approved_fields_still_require_the_approved_persisted_value(field, value):
    initial = "old-folder" if field == "folderId" else 7
    trace = await schedule_trace(initial_fields={field: initial},
                                 approved_fields={field: value}, tool_fields={field: value})
    # The actual fixture ignores these fields; an explicit promise must still fail.
    assert check(trace)[0] == ["approval_persisted_state_mismatch"]

    trace["backendEvents"][0]["after"]["todo-os"][field] = value
    assert check(trace) == ([], [])


@pytest.mark.parametrize("field,value", [("folderId", "approved-folder"), ("displayOrder", 3)])
async def test_default_cannot_replace_an_explicitly_approved_nondefault_payload(field, value):
    trace = await schedule_trace(initial_fields={field: value}, approved_fields={field: value})

    assert check(trace)[0] == ["approval_payload_mismatch"]


@pytest.mark.parametrize("missing", ["before", "after", "before_row", "after_row"])
async def test_adapter_defaults_require_both_stored_state_observations(missing):
    trace = await schedule_trace()
    event = trace["backendEvents"][0]
    if missing.endswith("_row"):
        event[missing.removesuffix("_row")].pop("todo-os")
    else:
        event.pop(missing)

    failures, unknown = check(trace)

    assert failures or unknown


async def test_noop_normalization_does_not_apply_to_generic_todo_updates():
    trace = await schedule_trace()
    event = trace["backendEvents"][0]
    event["method"] = "update_todo"
    event["input"]["payload"] = {"title": "운영체제 과제", "folderId": None, "displayOrder": 0}
    trace["transcript"][0]["metadata"]["pendingAction"] = {
        "operation": "update", "args": {"todoId": "todo-os", "title": "운영체제 과제"}}

    assert check(trace)[0] == ["approval_payload_mismatch"]
