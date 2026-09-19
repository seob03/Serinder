"""v3 read boundary: real tool registry, facts, and deterministic evidence."""
from copy import deepcopy
from datetime import datetime
import json

import pytest

from serinder_agent.backend_client import BackendError
from serinder_agent.v3.execution import ExecutionStep
from serinder_agent.v3.executor import execute_read, ingest_result
from serinder_agent.v3.facts import FactStore, accept_fact, normalize_todo


class ReadBackend:
    """Only the external boundary is replaced; tools and contracts stay real."""

    def __init__(self, *, notices=None, todos=None, planner=None):
        self.notices = notices if notices is not None else [{
            'id': 'notice-1', 'title': '자료구조 과제', 'text': '9월 30일까지 제출',
            'publishedAt': '2031-09-01', 'sourceUrl': 'https://school.test/notice/1',
        }]
        self.todos = todos or []
        self.planner = planner if planner is not None else {'scheduled': [], 'library': []}

    async def get_notice_list(self, cookie):
        return {'notices': deepcopy(self.notices)}

    async def search_notices(self, cookie, query, **kwargs):
        return {'notices': deepcopy(self.notices)}

    async def get_notice_detail(self, cookie, **kwargs):
        return deepcopy(self.notices[0])

    async def get_course_context(self, cookie, **kwargs):
        return {'course': {'id': 'course-1', 'name': '자료구조'}, 'notices': deepcopy(self.notices)}

    async def get_planner_items(self, cookie, planner_range, **kwargs):
        return deepcopy(self.planner)

    async def get_todo_candidates(self, cookie):
        return deepcopy(self.todos)

    async def get_sync_status(self, cookie):
        return {'lastSyncedAt': '2031-09-17T01:00:00Z', 'noticeCount': len(self.notices)}


def step(tool, operation, **args):
    return ExecutionStep(id='read-1', tool=tool, operation=operation, args=args)


def values(store, refs, kind):
    return [store.resolve(ref) for ref in refs if store.snapshot()[ref]['kind'] == kind]


@pytest.mark.parametrize('tool,operation,args,keys', [
    ('academic_list', 'list', {}, {'candidates'}),
    ('academic_search', 'search', {'query': '과제'}, {'candidates', 'selectedNotice'}),
    ('academic_detail', 'detail', {'noticeId': 'notice-1'}, {'notice'}),
    ('course_context', 'resolve', {'courseName': '자료구조'}, {'course', 'notices'}),
    ('sync_status', 'status', {}, {'lastSyncedAt', 'noticeCount'}),
])
async def test_registry_output_becomes_lossless_read_evidence(tool, operation, args, keys):
    output = await execute_read(ReadBackend(), 'test-session', step(tool, operation, **args))
    assert keys <= output.keys()
    store = FactStore('read-run')
    refs = ingest_result(store, tool, output, 'read-1')
    evidence = values(store, refs, 'read_result')
    assert evidence == [{'tool': tool, **output}]
    restored = FactStore('read-run', json.loads(json.dumps(store.snapshot())))
    assert [restored.resolve(ref) for ref in refs] == [store.resolve(ref) for ref in refs]
    if tool != 'sync_status':
        assert values(store, refs, 'notice')[0]['id'] == 'notice-1'


async def test_notice_period_uses_seoul_date_for_timezone_aware_publication():
    backend = ReadBackend(notices=[{
        'id': 'notice-midnight', 'title': '자정 공지', 'text': '내용',
        'publishedAt': '2031-09-16T15:30:00Z',
        'sourceUrl': 'https://school.test/notice/midnight',
    }])

    output = await execute_read(backend, 'test-session', step(
        'academic_list', 'list', dateFrom='2031-09-17', dateTo='2031-09-17',
    ))

    assert [notice['id'] for notice in output['candidates']] == ['notice-midnight']


async def test_notice_period_rejects_malformed_publication_instead_of_treating_it_as_empty():
    backend = ReadBackend(notices=[{
        'id': 'notice-invalid', 'title': '날짜 오류 공지', 'text': '내용',
        'publishedAt': 'not-a-date', 'sourceUrl': 'https://school.test/notice/invalid',
    }])

    with pytest.raises(ValueError, match='publishedAt'):
        await execute_read(backend, 'test-session', step(
            'academic_list', 'list', dateFrom='2031-09-17', dateTo='2031-09-17',
        ))


@pytest.mark.parametrize('tool,output', [
    ('academic_list', {'candidates': []}),
    ('academic_search', {'candidates': []}),
    ('todo_resolve', {'candidates': []}),
    ('course_context', {'notices': []}),
    ('sync_status', {'noticeCount': 0}),
    ('deadline_summary', {'deadlines': []}),
])
def test_empty_reads_are_evidence_not_scalar_contract_errors(tool, output):
    store = FactStore('empty-run')
    refs = ingest_result(store, tool, output, 'empty-read')
    assert values(store, refs, 'read_result') == [{'tool': tool, **output}]
    assert all(store.snapshot()[ref]['source'] == 'empty-read' for ref in refs)
    assert not values(store, refs, 'scalar')


@pytest.mark.parametrize('tool,output', [
    ('academic_list', {}), ('academic_search', {'candidates': None}),
    ('todo_resolve', {'candidates': 'invalid'}), ('academic_detail', {'notice': []}),
    ('course_context', {'notices': [], 'course': []}),
    ('planner_query', {'plannerData': {'scheduled': None, 'library': []}}),
    ('schedule_analysis', {'conflicts': [], 'free_slots': None}),
    ('schedule_analysis', {'free_slots': []}),
    ('sync_status', {'noticeCount': 'zero'}),
    ('deadline_summary', {'deadlines': None}), ('invented_tool', {}),
])
def test_malformed_reads_never_become_empty_success(tool, output):
    store = FactStore('invalid-run')
    with pytest.raises(ValueError):
        ingest_result(store, tool, output, 'read')
    assert store.snapshot() == {}


async def test_schedule_analysis_keeps_collisions_and_full_report_with_range():
    planner = {'scheduled': [
        {'id': 'lecture', 'type': 'IMPORTED_EVENT', 'title': '수업',
         'startsAt': '2031-09-17T09:00:00+09:00', 'endsAt': '2031-09-17T11:00:00+09:00'},
        {'id': 'task', 'type': 'PERSONAL_TODO', 'title': '과제',
         'startsAt': '2031-09-17T10:00:00+09:00', 'endsAt': '2031-09-17T12:00:00+09:00'},
    ], 'library': []}
    output = await execute_read(ReadBackend(), 'test-session', step(
        'schedule_analysis', 'analyze', plannerData=planner,
        **{'from': '2031-09-17', 'to': '2031-09-17'},
        workingHours={'start': '09:00', 'end': '13:00'}, minSlotMinutes=30,
    ))
    assert output['conflicts'] == [{'items': ['lecture', 'task']}]
    assert output['from'] == output['to'] == '2031-09-17'
    store = FactStore('schedule-run')
    refs = ingest_result(store, 'schedule_analysis', output, 'schedule-read')
    report = values(store, refs, 'read_result')[0]
    assert report['conflicts'] == [{'items': ['lecture', 'task']}]
    assert len(report['free_slots']) == 2
    assert values(store, refs, 'slots') == [output['free_slots']]
    assert values(store, refs, 'slot')[0]['start'] == '2031-09-17T12:00:00+09:00'


async def test_planner_keeps_full_scope_and_consistent_normalized_aliases():
    todo = {'id': 'todo-1', 'type': 'PERSONAL_TODO', 'title': '과제',
            'originalStartsAt': '2031-09-30T14:59:59Z',
            'startsAt': '2031-09-17T14:59:59Z', 'plannedStartAt': None, 'plannedEndAt': None}
    event = {'id': 'class', 'type': 'IMPORTED_EVENT', 'title': '수업'}
    library = {'id': 'library-1', 'type': 'PERSONAL_TODO', 'title': '미배치', 'inLibrary': True}
    output = await execute_read(ReadBackend(planner={'scheduled': [todo, event], 'unplaced_todos': [library]}),
        'test-session', step('planner_query', 'query', **{'from': '2031-09-17', 'to': '2031-09-18'}))
    assert output['scheduled'] == output['plannerData']['scheduled']
    assert output['unplaced_todos'] == output['plannerData']['library']
    assert output['scheduled'][0]['startsAt'] is None
    assert output['scheduled'][0]['dueAt'] == '2031-09-30T23:59:59+09:00'
    assert output['plannerData']['from'] == '2031-09-17'
    store = FactStore('planner-run')
    refs = ingest_result(store, 'planner_query', output, 'all-planner')
    assert [item['id'] for item in values(store, refs, 'todo')] == ['todo-1', 'library-1']
    assert len(values(store, refs, 'planner')[0]['scheduled']) == 2


async def test_deadline_read_uses_original_due_date_and_completed_filter():
    todos = [
        {'id': 'due', 'type': 'PERSONAL_TODO', 'originalStartsAt': '2031-09-30T14:59:59Z',
         'scheduledDate': '2031-09-17', 'plannedStartAt': None, 'plannedEndAt': None},
        {'id': 'placed', 'originalStartsAt': '2031-10-05T14:59:59Z', 'scheduledDate': '2031-09-30'},
        {'id': 'done', 'dueAt': '2031-09-30', 'completed': True},
        {'id': 'unknown', 'originalStartsAt': '2031-09-30T14:59:59Z', 'inLibrary': True},
        {'id': 'class', 'type': 'IMPORTED_EVENT', 'originalStartsAt': '2031-09-30T01:00:00Z'},
    ]
    output = await execute_read(ReadBackend(todos=todos), 'test-session', step(
        'deadline_summary', 'summarize', **{'from': '2031-09-30', 'to': '2031-09-30'}, includeCompleted=False))
    assert [item['id'] for item in output['deadlines']] == ['due']
    assert output['deadlines'][0]['dueAt'] == '2031-09-30T23:59:59+09:00'
    assert output['from'] == output['to'] == '2031-09-30'


def test_renormalization_and_fact_restore_do_not_nest_raw_provenance():
    wire = {'id': 'todo-1', 'originalStartsAt': '2031-09-30T14:59:59Z', 'plannedStartAt': None}
    normalized = normalize_todo(wire)
    store = FactStore('idempotent-run')
    ref = store.add('todo', normalized, 'todos/all')
    for _ in range(3):
        store = FactStore('idempotent-run', json.loads(json.dumps(store.snapshot())))
        assert store.add('todo', store.resolve(ref), 'todos/all') == ref
        assert store.resolve(ref) == normalized
    assert store.resolve(ref)['raw'] == wire
    assert 'raw' not in store.resolve(ref)['raw']


async def test_backend_failure_is_not_replaced_with_empty_evidence():
    class BrokenBackend(ReadBackend):
        async def get_notice_list(self, cookie):
            raise BackendError('READ_TIMEOUT', '조회 시간 초과')

    with pytest.raises(ValueError, match='READ_TIMEOUT'):
        await execute_read(BrokenBackend(), 'test-session', step('academic_list', 'list'))


@pytest.mark.parametrize('now,target', [
    (datetime.fromisoformat('2031-09-17T09:00:00+09:00'), '2031-09-30'),
    ('2030-12-31T16:00:00Z', '2031-09-30'),
])
def test_ae1_yearless_deadline_uses_explicit_run_year_and_records_context(now, target):
    store = FactStore('year-run')
    source = store.add('notice', {'text': '과제는 9월 30일까지 제출'}, 'academic_detail')
    ref = accept_fact(store, source, target, '9월 30일까지', now=now)
    assert store.resolve(ref) == target
    assert store.snapshot()[ref]['confirmed'] is False
    evidence = store.snapshot()[ref]['evidence'][0]
    assert evidence['source_ref'] == source
    assert evidence['quote'] == '9월 30일까지'
    assert evidence['inferred_year'] == 2031
    assert evidence['now'].startswith('2031-')


@pytest.mark.parametrize('text,target,now', [
    ('9월 30일까지', '2031-09-30', None),
    ('9월 30일까지', '2032-09-30', '2031-09-17T09:00:00+09:00'),
    ('9월 30일까지', '2031-09-30', '2031-09-17T09:00:00'),
    ('9월 30일까지', '2031-09-30T23:59:59+09:00', '2031-09-17T09:00:00+09:00'),
    ('9월 30일 또는 10월 1일까지', '2031-09-30', '2031-09-17T09:00:00+09:00'),
    ('2월 30일까지', '2031-02-28', '2031-09-17T09:00:00+09:00'),
])
def test_yearless_dates_reject_missing_ambiguous_or_overprecise_context(text, target, now):
    store = FactStore('year-run')
    source = store.add('notice', {'content': text}, 'academic_detail')
    before = store.snapshot()
    with pytest.raises(ValueError):
        accept_fact(store, source, target, text, now=now)
    assert store.snapshot() == before


def test_quote_cannot_strip_source_year_and_replace_it_with_run_year():
    store = FactStore('year-run')
    source = store.add('notice', {'content': '2030년 9월 30일까지 제출'}, 'academic_detail')
    with pytest.raises(ValueError):
        accept_fact(store, source, '2031-09-30', '9월 30일까지', now='2031-09-17T09:00:00+09:00')


@pytest.mark.parametrize('raw', [{'notices': None}, {'notices': {}}, {'notices': [None]}, {}, []])
async def test_raw_invalid_notice_collection_is_not_coerced_to_empty_by_registry(raw):
    class MalformedBackend(ReadBackend):
        async def get_notice_list(self, cookie):
            return raw

    with pytest.raises(ValueError):
        await execute_read(MalformedBackend(), 'test-session', step('academic_list', 'list'))


async def test_read_adapter_rejects_mutation_before_backend_side_effect():
    class WriteBackend(ReadBackend):
        writes = 0

        async def create_todo(self, cookie, payload):
            self.writes += 1
            return {'id': 'should-not-exist', 'title': payload['title']}

    backend = WriteBackend()
    with pytest.raises(ValueError, match='read'):
        await execute_read(backend, 'test-session', step('todo_mutation', 'create', title='금지'))
    assert backend.writes == 0


async def test_read_adapter_requires_resolved_inputs_before_calling_tools():
    unresolved = ExecutionStep(id='read', tool='academic_list', operation='list', deferredArgs=['query'])
    with pytest.raises(ValueError, match='resolved'):
        await execute_read(ReadBackend(), 'test-session', unresolved)


async def test_deadline_summary_joins_placement_by_type_and_id_without_replacing_deadline():
    todos = [{'id': 'same-id', 'type': 'PERSONAL_TODO', 'originalStartsAt': '2031-09-30T14:59:59Z',
              'plannedStartAt': None, 'plannedEndAt': None}]
    planner = {'scheduled': [
        {'id': 'same-id', 'type': 'IMPORTED_EVENT', 'startsAt': '2031-09-17T01:00:00Z', 'endsAt': '2031-09-17T02:00:00Z'},
        {'id': 'same-id', 'type': 'PERSONAL_TODO', 'originalStartsAt': '2031-10-05T14:59:59Z',
         'scheduledDate': '2031-09-18', 'plannedStartAt': '2031-09-18T05:00:00Z',
         'plannedEndAt': '2031-09-18T06:00:00Z'},
    ], 'library': []}
    output = await execute_read(ReadBackend(todos=todos), 'test-session', step(
        'deadline_summary', 'summarize', plannerData=planner,
        **{'from': '2031-09-30', 'to': '2031-09-30'}))
    item = output['deadlines'][0]
    assert item['dueAt'] == '2031-09-30T23:59:59+09:00'
    assert item['scheduledDate'] == '2031-09-18'
    assert item['startsAt'] == '2031-09-18T14:00:00+09:00'
    assert normalize_todo(item) == item


def test_invalid_later_todo_does_not_partially_ingest_candidates():
    store = FactStore('atomic-run')
    store.add('notice', {'title': '기존 근거'}, 'prior-read')
    before = store.snapshot()
    with pytest.raises(ValueError):
        ingest_result(store, 'todo_resolve', {'candidates': [
            {'id': 'valid', 'dueAt': '2031-09-30'}, {'id': 'bad', 'dueAt': 'not-a-date'},
        ]}, 'failed-read')
    assert store.snapshot() == before


def test_explicit_source_year_is_not_replaced_by_now():
    store = FactStore('year-run')
    source = store.add('notice', {'content': '2030년 9월 30일까지 제출'}, 'academic_detail')
    ref = accept_fact(store, source, '2030-09-30', '2030년 9월 30일까지', now='2031-09-17T09:00:00+09:00')
    assert store.resolve(ref) == '2030-09-30'
    assert 'inferred_year' not in store.snapshot()[ref]['evidence'][0]


@pytest.mark.parametrize('tool,operation,args,raw', [
    ('course_context', 'resolve', {'courseName': '자료구조'}, {'course': {}, 'notices': None}),
    ('planner_query', 'query', {'from': '2031-09-17', 'to': '2031-09-17'}, {}),
    ('sync_status', 'status', {}, {}),
])
async def test_other_malformed_read_payloads_do_not_become_empty_results(tool, operation, args, raw):
    class MalformedBackend(ReadBackend):
        async def get_course_context(self, *args, **kwargs):
            return raw

        async def get_planner_items(self, *args, **kwargs):
            return raw

        async def get_sync_status(self, *args, **kwargs):
            return raw

    with pytest.raises(ValueError):
        await execute_read(MalformedBackend(), 'test-session', step(tool, operation, **args))


async def test_deadline_join_with_fixture_placement_remains_idempotent():
    output = await execute_read(ReadBackend(todos=[{
        'id': 'task', 'dueAt': '2031-09-30', 'plannedStartAt': None, 'plannedEndAt': None,
    }]), 'test-session', step('deadline_summary', 'summarize', plannerData={'scheduled': [{
        'id': 'task', 'startsAt': '2031-09-17T10:00:00+09:00', 'endsAt': '2031-09-17T11:00:00+09:00',
    }], 'library': []}, **{'from': '2031-09-30', 'to': '2031-09-30'}))
    item = output['deadlines'][0]
    assert item['startsAt'] == '2031-09-17T10:00:00+09:00'
    assert normalize_todo(item) == item


async def test_library_collection_does_not_invent_deadline_from_synthetic_original_date():
    output = await execute_read(ReadBackend(planner={'scheduled': [], 'library': [{
        'id': 'library-task', 'originalStartsAt': '2031-09-17T15:00:00Z',
    }]}), 'test-session', step('planner_query', 'query', **{'from': '2031-09-17', 'to': '2031-09-18'}))
    library = output['plannerData']['library'][0]
    assert library['inLibrary'] is True
    assert library['dueAt'] is None


async def test_fixture_planner_chain_emits_selectable_slots_for_earliest_smoke():
    from test_graph_v3_execution import FixtureBackendClient

    backend = FixtureBackendClient(fixture_profile='robust')
    bounds = {'from': '2026-09-10T00:00:00+09:00', 'to': '2026-09-10T23:59:59.999999+09:00'}
    planner = await execute_read(backend, 'fixture-session', step('planner_query', 'query', **bounds))
    store = FactStore('slot-smoke')
    refs = ingest_result(store, 'planner_query', planner, 'planner-read')
    data = values(store, refs, 'planner')[0]
    analysis = await execute_read(backend, 'fixture-session', step(
        'schedule_analysis', 'analyze', plannerData=data, minSlotMinutes=30, **bounds))
    slots = ingest_result(store, 'schedule_analysis', analysis, 'analysis-read')
    assert values(store, slots, 'slot')
@pytest.mark.asyncio
async def test_real_todo_resolution_preserves_deadline_and_placement_from_source():
    from test_graph_v3_execution import FixtureBackendClient
    from serinder_agent.v3.executor import execute_read
    from serinder_agent.v3.execution import ExecutionStep
    backend = FixtureBackendClient(fixture_profile='robust')
    step = ExecutionStep(id='lookup', tool='todo_resolve', operation='resolve', args={'query': '과제'})
    output = await execute_read(backend, 'fixture', step)
    candidate = next(row for row in output['candidates'] if row['id'] == 'todo-os')
    original = backend.todos['todo-os']
    assert candidate['dueAt'] == original['dueAt']
    assert candidate['deadlineKnown'] is True
    assert candidate['startsAt'] == original['startsAt']
    assert candidate['inLibrary'] == original['inLibrary']


def test_each_deadline_item_has_an_individual_todo_reference_for_ranking():
    store = FactStore('ranking')
    refs = ingest_result(store, 'deadline_summary', {'deadlines': [
        {'id': 'first', 'title': '빠른 일', 'dueAt': '2026-09-08'},
        {'id': 'second', 'title': '늦은 일', 'dueAt': '2026-09-11'},
    ]}, 'deadline-query')
    snapshot = store.snapshot()
    assert {store.resolve(ref, kind='todo')['id'] for ref in refs if snapshot[ref]['kind'] == 'todo'} == {'first', 'second'}
