"""Actual fixture tools with scripted model proposals, NOT accuracy scores."""
from copy import deepcopy

import pytest
from langgraph.checkpoint.memory import MemorySaver

from test_graph_v3_execution import ScriptedPlanner, FixtureBackendClient, invoke, ref_of


def test_fixture_calendar_adapter_accepts_date_only_deadlines():
    from evaluate_fixture_e2e import _dt
    assert _dt('2026-09-11').isoformat() == '2026-09-11T00:00:00+09:00'


@pytest.mark.asyncio
async def test_fixture_preserves_approved_deadline_precision_on_create_and_update():
    backend = FixtureBackendClient(fixture_profile='robust')
    created = await backend.create_todo('', {'title': '시간 마감',
        'dueDate': '2026-09-29T14:00:00+09:00', 'allDay': False})
    assert created['allDay'] is False
    updated = await backend.update_todo('', created['id'], {'dueDate': '2026-09-30', 'allDay': True})
    assert updated['allDay'] is True
    assert updated['dueAt'] == '2026-09-30'


@pytest.mark.asyncio
@pytest.mark.parametrize('yearless', [False, True])
async def test_notice_deadline_evidence_is_used_in_actual_saved_todo(yearless):
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    if yearless:
        # Separate fault fixture, not a change to the original 60-question world.
        backend.notices[0]['content'] = '9월 30일까지 이수하세요.'
    planner = ScriptedPlanner('create', [
        {'kind': 'search_notices', 'goal_id': 'g1', 'query': '폭력예방교육'},
        lambda c: {'kind': 'read_notice', 'goal_id': 'g1', 'notice': {'ref': ref_of(c, 'notice')}},
        lambda c: {'kind': 'extract_fact', 'goal_id': 'g1', 'source': {'ref': ref_of(c, 'notice')},
                   'value': '2026-09-30', 'quote': '9월 30일까지' if yearless else '2026년 9월 30일'},
        lambda c: {'kind': 'create_todo', 'goal_id': 'g1', 'title': {'ref': ref_of(c, 'notice'), 'field': 'title'},
                   'due_date': {'ref': ref_of(c, 'scalar'), 'field': 'value'}},
    ])
    before = deepcopy(backend.todos)
    first = await invoke(planner, backend, saver, question='폭력예방교육 공지의 이수 기한을 확인하고 이번 주 Todo로 등록해줘')
    assert first.status == 'awaiting_approval', first.answer
    assert backend.todos == before
    final = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'approved': True})
    assert final.status == 'completed', final.answer
    created = [todo for key, todo in backend.todos.items() if key not in before]
    assert len(created) == 1
    assert created[0]['dueAt'] == '2026-09-30'
    assert '폭력예방교육' in final.answer and '2026-09-30' in final.answer


@pytest.mark.asyncio
async def test_earliest_slot_is_selected_by_code_and_saved_after_two_approvals():
    from serinder_agent.v3.models import GoalPlan
    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            return GoalPlan(goals=[
                {'id': 'g1', 'kind': 'create', 'description': '과제 만들기'},
                {'id': 'g2', 'kind': 'place', 'description': '가장 이른 빈 시간에 배치', 'depends_on': ['g1']},
            ])
    period = {'kind': 'explicit', 'date': '2026-09-10'}
    planner = Planner('create', [
        {'kind': 'create_todo', 'goal_id': 'g1', 'title': '슬롯 검증 과제', 'due_date': '2026-09-11'},
        {'kind': 'list_planner', 'goal_id': 'g2', 'period': period},
        lambda c: {'kind': 'analyze_schedule', 'goal_id': 'g2', 'period': period,
                   'planner': {'ref': ref_of(c, 'planner')}, 'duration': 30},
        lambda c: {'kind': 'select', 'goal_id': 'g2', 'rule': 'earliest', 'candidates': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == 'slot']},
        lambda c: {'kind': 'place_schedule', 'goal_id': 'g2', 'target': {'ref': ref_of(c, 'todo')},
                   'start': {'ref': c['selected_facts']['g2']['slot'], 'field': 'start'}, 'duration': 30},
    ])
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    first = await invoke(planner, backend, saver)
    second = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'approved': True})
    assert second.status == 'awaiting_approval', second.answer
    starts = [fact['value']['start'] for fact in second.metadata['facts'].values() if fact['kind'] == 'slot']
    assert second.metadata['pendingAction']['args']['start'] == min(starts)
    final = await invoke(planner, backend, saver, resume={'interruptId': second.metadata['interruptId'], 'approved': True})
    assert final.status == 'completed', final.answer
    created = next(todo for todo in backend.todos.values() if todo['title'] == '슬롯 검증 과제')
    assert created['startsAt'] == min(starts)


@pytest.mark.asyncio
async def test_confirmed_period_is_carried_to_subsequent_analysis():
    planner = ScriptedPlanner('read', [
        {'kind': 'list_planner', 'goal_id': 'g1'},
        lambda c: {'kind': 'analyze_schedule', 'goal_id': 'g1', 'planner': {'ref': ref_of(c, 'planner')}},
        lambda c: {'kind': 'answer', 'goal_id': 'g1', 'evidence': [{'ref': ref_of(c, 'slots')}]},
    ])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    assert first.metadata['missingFields'] == ['period']
    final = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'fields': {'period': {'kind': 'week', 'weekOffset': 0}}})
    assert final.status == 'completed', final.answer
    assert planner.goal_calls == 1
    assert sum(e['type'] == 'needs_input' for e in final.metadata['events']) == 1
