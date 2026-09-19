"""Goal outcomes through the real graph and fixture, not model accuracy tests."""
from copy import deepcopy

import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.v3.models import GoalPlan
from test_graph_v3_execution import ScriptedPlanner, FixtureBackendClient, invoke


def result_ref(context, tool):
    return next(ref for ref, entry in reversed(list(context['facts'].items()))
                if entry['kind'] == 'read_result' and entry['value']['tool'] == tool)


class ConditionalPlanner(ScriptedPlanner):
    async def goals(self, question, **kwargs):
        self.goal_calls += 1
        return GoalPlan(goals=[{'id': 'g1', 'kind': 'update', 'description': question,
            'condition': {'kind': 'target_exists', 'query': '폭력예방교육'}}])


@pytest.mark.asyncio
async def test_empty_conditional_lookup_completes_without_approval_or_write():
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    backend.todos = {}
    planner = ConditionalPlanner('update', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '폭력예방교육'},
        lambda c: {'kind': 'no_change', 'goal_id': 'g1',
                   'evidence': {'ref': result_ref(c, 'todo_resolve')}},
    ])
    response = await invoke(planner, backend, saver, question='기존 폭력예방교육 Todo가 있으면 수정해줘')
    assert response.status == 'completed', response.answer
    assert '없어 변경하지 않았습니다' in response.answer
    assert backend.todos == {}
    assert not any(event['type'] in {'awaiting_approval', 'write_attempt'} for event in response.metadata['events'])


@pytest.mark.asyncio
async def test_existing_conditional_target_requires_approval_and_verified_update():
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    planner = ConditionalPlanner('update', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '폭력예방교육'},
        lambda c: {'kind': 'update_todo', 'goal_id': 'g1', 'target': {'ref': next(
            ref for ref, fact in c['facts'].items() if fact['kind'] == 'todo')}, 'due_date': '2026-09-30'},
    ])
    before = deepcopy(backend.todos)
    first = await invoke(planner, backend, saver)
    if first.metadata.get('pendingKind') == 'selection':
        first = await invoke(planner, backend, saver,
            resume={'interruptId': first.metadata['interruptId'], 'selection': 1})
    assert first.status == 'awaiting_approval', first.answer
    assert backend.todos == before
    target = first.metadata['pendingAction']['args']['itemId']
    response = await invoke(planner, backend, saver,
        resume={'interruptId': first.metadata['interruptId'], 'approved': True})
    assert response.status == 'completed', response.answer
    assert backend.todos[target]['dueAt'] == '2026-09-30'
    assert backend.todos[target]['allDay'] is True


@pytest.mark.asyncio
async def test_failed_lookup_cannot_become_successful_no_change():
    class BrokenBackend(FixtureBackendClient):
        async def get_todo_candidates(self, cookie):
            raise TimeoutError('lookup did not finish')
    backend = BrokenBackend()
    planner = ConditionalPlanner('update', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '폭력예방교육'},
        *[{'kind': 'no_change', 'goal_id': 'g1', 'evidence': {'ref': 'not-a-read'}}] * 3,
    ])
    before = deepcopy(backend.todos)
    response = await invoke(planner, backend, MemorySaver())
    assert response.status == 'error'
    assert backend.todos == before
    assert not any(event['type'] in {'goal_satisfied', 'awaiting_approval', 'write_attempt'}
                   for event in response.metadata['events'])


@pytest.mark.asyncio
@pytest.mark.parametrize('matched', [False, True])
async def test_comparison_returns_missing_task_conclusion_not_just_sources(matched):
    backend = FixtureBackendClient()
    backend.notices = [{'id': 'notice-only', 'title': '제출 과제 공지', 'content': '9월 9일까지 제출',
                        'publishedAt': '2026-09-07T09:00:00+09:00', 'courseName': '실습'}]
    backend.todos = {'todo-only': {'id': 'todo-only', 'title': '제출 과제', 'dueAt': '2026-09-09',
                                  'type': 'TODO', 'completed': False}}

    def answer(context):
        notices, todos = result_ref(context, 'academic_list'), result_ref(context, 'deadline_summary')
        notice = next(ref for ref, entry in context['facts'].items() if entry['kind'] == 'notice')
        todo = next(ref for ref, entry in context['facts'].items() if entry['kind'] == 'todo')
        return {'kind': 'answer', 'goal_id': 'g1', 'evidence': [{'ref': notices}, {'ref': todos}],
            'comparison': {'kind': 'missing_todos', 'notices': {'ref': notices}, 'todos': {'ref': todos},
                'matches': [{'notice': {'ref': notice}, 'todo': {'ref': todo}}] if matched else [],
                'unmatched': [] if matched else [{'ref': notice}]}}

    planner = ScriptedPlanner('compare', [
        {'kind': 'list_notices', 'goal_id': 'g1'},
        {'kind': 'summarize_deadlines', 'goal_id': 'g1', 'period': {'kind': 'week', 'weekOffset': 0}},
        answer,
    ])
    response = await invoke(planner, backend, MemorySaver(), question='공지와 마감 Todo를 비교해 빠진 일을 찾아줘')
    assert response.status == 'completed', response.answer
    assert ('누락된 Todo가 없습니다' if matched else '누락된 Todo: 제출 과제 공지') in response.answer


@pytest.mark.asyncio
async def test_comparison_without_typed_conclusion_cannot_complete():
    planner = ScriptedPlanner('compare', [
        {'kind': 'list_notices', 'goal_id': 'g1'},
        {'kind': 'summarize_deadlines', 'goal_id': 'g1', 'period': {'kind': 'week', 'weekOffset': 0}},
        *[lambda c: {'kind': 'answer', 'goal_id': 'g1', 'evidence': [
            {'ref': result_ref(c, 'academic_list')}, {'ref': result_ref(c, 'deadline_summary')}]}] * 3,
    ])
    response = await invoke(planner, FixtureBackendClient(), MemorySaver())
    assert response.status == 'error'
    assert not any(event['type'] == 'goal_satisfied' for event in response.metadata['events'])
