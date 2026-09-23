from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from serinder_agent.v4.interpretation import decide_interpretation, to_legacy_request
from serinder_agent.v4.interpretation_models import InterpretationOutput


def _parsed(payload):
    return InterpretationOutput.model_validate({"interpretation": payload}).interpretation


def test_missing_date_remains_same_workflow():
    result = _parsed({"status": "resolved", "operations": [{
        "kind": "set_schedule", "inputs": {"target_query": "컴네 복습", "date": None, "start": None},
    }]})
    decision = decide_interpretation(result)
    assert decision.action == "dispatch_single"
    request = to_legacy_request(decision.operation, {
        "timezone": "Asia/Seoul", "reference_now": datetime(2026, 9, 23, tzinfo=ZoneInfo("Asia/Seoul")),
    })
    assert request.kind == "set_schedule"
    assert request.inputs.date is None
    assert request.inputs.target_query == "컴네 복습"
    assert request.status == "draft"


@pytest.mark.parametrize("kind,inputs", [
    ("list_todos", {"period": "이번 주"}), ("list_schedule", {"period": "이번 주"}),
    ("list_notices", {}), ("search_notices", {"query": "시험"}),
    ("create_todo", {"title": "미팅", "timing": {"kind": "scheduled", "date": "2026-09-24", "start": "10:00"}}),
    ("update_todo", {
        "target_query": "장보기",
        "title": "주말 장보기",
        "date": "2026-09-25",
        "date_role": "placement",
    }),
    ("delete_todo", {"target_query": "장보기"}),
    ("create_todos_from_notices", {"course_query": "컴네"}),
    ("set_schedule", {"target_query": "컴네 복습", "date": "2026-09-24", "start": "10:00"}),
    ("move_schedule", {"target_query": "컴네 복습", "date": "2026-09-24", "start": "10:00"}),
    ("resize_schedule", {"target_query": "컴네 복습", "duration_minutes": 90}),
    ("clear_schedule", {"target_query": "컴네 복습", "mode": "time_only"}),
])
def test_all_atomic_drafts_preserve_kind_and_inputs(kind, inputs):
    result = _parsed({"status": "resolved", "operations": [{"kind": kind, "inputs": inputs}]})
    request = to_legacy_request(result.operations[0], {
        "timezone": "Asia/Seoul", "reference_now": datetime(2026, 9, 23, tzinfo=ZoneInfo("Asia/Seoul")),
    })
    assert request.kind == kind
    for field, value in inputs.items():
        actual = getattr(request.inputs, field)
        if isinstance(value, dict):
            assert actual.model_dump(exclude_none=True) == value
        else:
            assert actual == value


def test_multiple_operations_are_rejected_before_reads():
    result = _parsed({"status": "resolved", "operations": [
        {"kind": "list_todos", "inputs": {}}, {"kind": "list_notices", "inputs": {}},
    ]})
    decision = decide_interpretation(result)
    assert decision.action == "reject"
    assert decision.reason == "COMPOSITION_NOT_ENABLED"


def test_split_same_todo_title_and_date_only_placement_are_coalesced():
    result = _parsed({"status": "resolved", "operations": [
        {"kind": "update_todo", "inputs": {
            "target_query": "장보기", "title": "채소 장보기",
        }},
        {"kind": "move_schedule", "inputs": {
            "target_query": "장보기", "date": "이번 주 금요일", "start": None,
        }},
    ]})

    decision = decide_interpretation(result)

    assert decision.action == "dispatch_single"
    assert decision.operation.kind == "update_todo"
    assert decision.operation.inputs.title == "채소 장보기"
    assert decision.operation.inputs.date == "이번 주 금요일"
    assert decision.operation.inputs.date_role == "placement"


@pytest.mark.parametrize("schedule_inputs", [
    {"target_query": "다른 Todo", "date": "이번 주 금요일", "start": None},
    {"target_query": "장보기", "date": "이번 주 금요일", "start": "10:00"},
])
def test_unrelated_or_timed_schedule_is_not_silently_coalesced(schedule_inputs):
    result = _parsed({"status": "resolved", "operations": [
        {"kind": "update_todo", "inputs": {
            "target_query": "장보기", "title": "채소 장보기",
        }},
        {"kind": "move_schedule", "inputs": schedule_inputs},
    ]})

    decision = decide_interpretation(result)

    assert decision.action == "reject"
    assert decision.reason == "COMPOSITION_NOT_ENABLED"


def test_registered_but_unconnected_notice_create_is_rejected():
    result = _parsed({"status": "resolved", "operations": [
        {"kind": "create_todos_from_notices", "inputs": {"course_query": "컴네"}},
    ]})
    decision = decide_interpretation(result)
    assert decision.action == "reject"
    assert decision.reason == "UNCONNECTED_CAPABILITY"
