"""Read-only DTO fixtures from CalendarItemService.todoResponse/TodoController.

The Java API returns CalendarItemResponse for /api/todos/all as well as planner
items. In particular, startsAt is a display date, not a planned start or dueAt.
"""

from copy import deepcopy
from contextlib import closing
from datetime import datetime, timezone
import json

import httpx
import pytest


def calendar_todo(**changes):
    item = {
        "type": "PERSONAL_TODO",
        "id": "todo-1",
        "title": "운영체제 과제",
        "startsAt": "2026-09-17T14:59:59Z",
        "originalStartsAt": "2026-09-30T14:59:59Z",
        "endsAt": "2026-09-17T02:00:00Z",
        "allDay": False,
        "completed": False,
        "completedAt": None,
        "color": "#ffffff",
        "courseId": None,
        "courseName": "운영체제",
        "important": False,
        "folderId": None,
        "folderName": None,
        "displayOrder": 0,
        "displayOrderByDate": {"2026-09-17": 0},
        "scheduledDate": "2026-09-17",
        "inLibrary": False,
        "userModified": True,
        "plannedStartAt": "2026-09-17T01:00:00Z",
        "plannedEndAt": "2026-09-17T02:00:00Z",
    }
    return item | changes


def test_actual_all_todos_response_separates_original_due_from_planned_times():
    from serinder_agent.v3.facts import normalize_todo

    source = calendar_todo()
    before = deepcopy(source)
    result = normalize_todo(source)

    assert "dueAt" not in source
    assert result["dueAt"] == "2026-09-30T23:59:59+09:00"
    assert result["duePrecision"] == "datetime"
    assert result["deadlineKnown"] is True
    assert result["startsAt"] == "2026-09-17T10:00:00+09:00"
    assert result["endsAt"] == "2026-09-17T11:00:00+09:00"
    assert result["scheduledDate"] == "2026-09-17"
    assert result["id"] == "todo-1"
    assert result["type"] == "PERSONAL_TODO"
    assert result["title"] == "운영체제 과제"
    assert result["completed"] is False
    assert result["inLibrary"] is False
    assert result["courseName"] == "운영체제"
    assert result["raw"] == before
    result["raw"]["displayOrderByDate"]["2026-09-17"] = 99
    assert source == before


def test_display_start_and_original_end_do_not_invent_a_planned_interval():
    from serinder_agent.v3.facts import normalize_todo

    result = normalize_todo(calendar_todo(plannedStartAt=None, plannedEndAt=None))

    assert result["startsAt"] is None
    assert result["endsAt"] is None
    assert result["dueAt"] == "2026-09-30T23:59:59+09:00"


def test_library_synthetic_original_date_remains_unknown():
    from serinder_agent.v3.facts import normalize_todo

    source = calendar_todo(
        originalStartsAt="2026-09-16T15:00:00Z", allDay=True,
        inLibrary=True, scheduledDate=None, plannedStartAt=None, plannedEndAt=None,
    )
    result = normalize_todo(source)

    assert result["dueAt"] is None
    assert result["duePrecision"] is None
    assert result["deadlineKnown"] is False
    assert result["raw"]["originalStartsAt"] == "2026-09-16T15:00:00Z"


def test_explicit_library_due_date_retains_date_precision_and_is_idempotent():
    from serinder_agent.v3.facts import normalize_todo

    result = normalize_todo(calendar_todo(inLibrary=True, dueAt="2026-09-30"))

    assert result["dueAt"] == "2026-09-30"
    assert result["duePrecision"] == "date"
    assert result["deadlineKnown"] is True
    assert normalize_todo(result) == result


def test_all_day_original_instant_retains_seoul_calendar_date():
    from serinder_agent.v3.facts import normalize_todo

    result = normalize_todo(calendar_todo(originalStartsAt="2026-09-29T15:00:00Z", allDay=True))

    assert result["dueAt"] == "2026-09-30"
    assert result["duePrecision"] == "date"


@pytest.mark.parametrize("override", [{"dueAt": None}, {"deadlineKnown": False}])
def test_explicit_unknown_deadline_does_not_fall_back_to_original(override):
    from serinder_agent.v3.facts import normalize_todo

    result = normalize_todo(calendar_todo(**override))
    assert result["dueAt"] is None
    assert result["deadlineKnown"] is False


@pytest.mark.parametrize("field,value", [
    ("dueAt", "2026-02-30"),
    ("dueAt", "20260930"),
    ("originalStartsAt", "2026-09-30T23:59:59"),
    ("plannedStartAt", "2026-09-17"),
    ("plannedEndAt", "2026-09-17T25:00:00+09:00"),
    ("scheduledDate", "2026-09-17garbage"),
    ("endsAt", "2026-09-17T11:00:00+25:00"),
    ("dueAt", ""),
    ("dueAt", 123),
])
def test_malformed_dates_fail_instead_of_becoming_missing_facts(field, value):
    from serinder_agent.v3.facts import normalize_todo

    with pytest.raises(ValueError):
        normalize_todo(calendar_todo(**{field: value}))


def test_actual_dto_deadline_range_is_independent_of_placement_date():
    from serinder_agent.v3.facts import deadline_summary

    result = deadline_summary([
        calendar_todo(id="due-in-range"),
        calendar_todo(id="placed-in-range", originalStartsAt="2026-10-05T14:59:59Z", scheduledDate="2026-09-30"),
        calendar_todo(id="unknown-library", inLibrary=True),
    ], from_date="2026-09-30", to_date="2026-09-30")

    assert [item["id"] for item in result] == ["due-in-range"]


@pytest.mark.parametrize("field,value", [
    ("completed", "false"), ("inLibrary", "false"),
    ("deadlineKnown", "true"), ("allDay", 1),
    ("duePrecision", "minute"),
])
def test_invalid_flags_or_precision_cannot_change_date_meaning(field, value):
    from serinder_agent.v3.facts import normalize_todo

    with pytest.raises(ValueError):
        normalize_todo(calendar_todo(**{field: value}))


def test_explicit_day_precision_is_not_promoted_to_a_precise_instant():
    from serinder_agent.v3.facts import normalize_todo

    result = normalize_todo(calendar_todo(dueAt="2026-09-29T15:00:00Z", duePrecision="date"))
    assert result["dueAt"] == "2026-09-30"
    assert result["duePrecision"] == "date"


def test_day_only_due_cannot_claim_datetime_precision():
    from serinder_agent.v3.facts import normalize_todo

    with pytest.raises(ValueError):
        normalize_todo(calendar_todo(dueAt="2026-09-30", duePrecision="datetime"))


class DeadlineTodoAPI:
    """HTTP fixture for TodoService normalization and CalendarItemResponse.

    Uses the real Python BackendClient. Java maps dueAt to originalStartsAt,
    normalizes allDay values to Seoul midnight, and preserves omitted PATCH flags.
    """

    def __init__(self, *, existing=False, all_day=True, in_library=False):
        self.item = calendar_todo(
            originalStartsAt='2026-09-29T15:00:00Z' if all_day else '2026-09-30T14:59:59Z',
            allDay=all_day, endsAt=None, plannedStartAt=None, plannedEndAt=None,
            inLibrary=in_library, scheduledDate=None if in_library else '2026-09-30',
        ) if existing else None
        self.writes = []

    def __call__(self, request):
        from serinder_agent.date_range import SEOUL

        if request.method == 'GET':
            assert request.url.path == '/api/todos/all'
            row = deepcopy(self.item)
            return httpx.Response(200, json=[row] if row else [])
        assert request.method in ('POST', 'PATCH')
        assert request.url.path == ('/api/todos' if request.method == 'POST' else '/api/todos/todo-1')
        body = json.loads(request.content)
        self.writes.append(body)
        if self.item is None:
            self.item = calendar_todo(endsAt=None, plannedStartAt=None, plannedEndAt=None, inLibrary=False)
        all_day = body.get('allDay', self.item['allDay'])
        due = body.get('dueAt', self.item['originalStartsAt'])
        if len(due) == 10:
            if not all_day:
                return httpx.Response(400, json={'code': 'VALIDATION_ERROR'})
            instant = datetime.fromisoformat(due).replace(tzinfo=SEOUL)
        else:
            instant = datetime.fromisoformat(due.replace('Z', '+00:00')).astimezone(SEOUL)
        if all_day:
            instant = instant.replace(hour=0, minute=0, second=0, microsecond=0)
        stored = instant.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
        self.item.update(originalStartsAt=stored, allDay=all_day, title=body.get('title', self.item['title']))
        if not self.item['inLibrary']:
            self.item['scheduledDate'] = instant.date().isoformat()
        return httpx.Response(200, json=deepcopy(self.item))


@pytest.mark.asyncio
@pytest.mark.parametrize('operation,initial_all_day,in_library', [
    ('create', True, False), ('update', True, False),
    ('update', False, False), ('update', True, True),
])
@pytest.mark.parametrize('due,expected,all_day', [
    ({'kind': 'explicit', 'date': '2026-09-30', 'time': '23:59'}, '2026-09-30T23:59:00+09:00', False),
    ('2026-09-30T18:04:05.123456Z', '2026-10-01T03:04:05.123456+09:00', False),
    ('2026-09-30', '2026-09-30', True),
])
async def test_approved_deadline_round_trip_through_actual_backend_client(
    operation, initial_all_day, in_library, due, expected, all_day,
):
    from serinder_agent.backend_client import BackendClient
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.journal import MutationJournal, payload_fingerprint
    from serinder_agent.v3.models import parse_action
    from serinder_agent.v3.mutations import prepare_mutation, execute_mutation

    api = DeadlineTodoAPI(existing=operation == 'update', all_day=initial_all_day, in_library=in_library)
    client = BackendClient('http://java.test', transport=httpx.MockTransport(api))
    facts = FactStore('deadline')
    raw = {'kind': operation + '_todo', 'goal_id': 'g', 'title': '마감 과제', 'due_date': due}
    if api.item:
        raw['target'] = {'ref': facts.add('todo', api.item, 'read')}
    step = compile_action(parse_action(raw), facts, now=datetime.fromisoformat('2026-09-17T09:00:00+09:00')).step
    before = await prepare_mutation(client, 'JSESSIONID=fixture', step)
    binding = {'tool': step.tool.value, 'operation': step.operation.value, 'args': deepcopy(step.args), 'before': before}
    try:
        with closing(MutationJournal(':memory:')) as journal:
            result = await execute_mutation(client, 'JSESSIONID=fixture', step, before=before,
                journal=journal, owner='owner', thread_id='thread', run_id='deadline', action_id='g',
                approval={'fingerprint': payload_fingerprint(binding)})
    finally:
        await client.aclose()

    assert len(api.writes) == 1
    assert api.writes[0]['dueAt'] == binding['args']['dueDate'] == expected
    assert api.writes[0]['allDay'] is binding['args']['allDay'] is all_day
    assert result['status'] == 'succeeded', result
    todo = result['output']['todo']
    assert todo['dueAt'] == expected
    assert todo['duePrecision'] == ('date' if all_day else 'datetime')
    assert todo['allDay'] is all_day
    assert todo['inLibrary'] is in_library
    assert 'dueAt' not in api.item
    if in_library:
        from serinder_agent.v3.facts import normalize_todo
        assert todo['deadlineKnown'] is True
        assert normalize_todo(api.item)['dueAt'] is None
