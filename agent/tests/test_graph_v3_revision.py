"""Replan only affected unfinished obligations, preserving verified writes."""
from copy import deepcopy

import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.v3.models import GoalPlan
from test_graph_v3_execution import ScriptedPlanner, FixtureBackendClient, invoke, ref_of


class RevisionPlanner(ScriptedPlanner):
    revision_context = None

    def __init__(self, invalid=None):
        self.invalid = invalid
        super().__init__('update', [
            {'kind': 'create_todo', 'goal_id': 'saved', 'title': '저장한 메모'},
            {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제 알파'},
            {'kind': 'update_todo', 'goal_id': 'g1', 'title': '수정 전 요청'},
            {'kind': 'delete_todo', 'goal_id': 'g1'},
            {'kind': 'list_planner', 'goal_id': 'g2', 'period': {'kind': 'week', 'weekOffset': 0}},
            lambda c: {'kind': 'answer', 'goal_id': 'g2', 'evidence': [{'ref': ref_of(c, 'planner')}]},
            {'kind': 'list_notices', 'goal_id': 'independent'},
            lambda c: {'kind': 'answer', 'goal_id': 'independent', 'evidence': [{'ref': ref_of(c, 'notice')}]},
        ])

    async def goals(self, question, **kwargs):
        self.goal_calls += 1
        return GoalPlan(goals=[
            {'id': 'saved', 'kind': 'create', 'description': '메모 생성'},
            {'id': 'g1', 'kind': 'update', 'description': '과제 알파 제목 수정'},
            {'id': 'g2', 'kind': 'read', 'description': '수정한 Todo 확인', 'depends_on': ['g1']},
            {'id': 'independent', 'kind': 'read', 'description': '공지 확인'},
        ])

    async def revise(self, question, **context):
        self.revision_context = deepcopy(context)
        goals = [
            {'id': 'g1', 'kind': 'delete', 'description': '과제 알파 삭제'},
            {'id': 'g2', 'kind': 'read', 'description': '삭제 후 남은 Todo 확인', 'depends_on': ['g1']},
        ]
        if self.invalid == 'omission':
            goals.pop()
        elif self.invalid == 'completed':
            goals.append({'id': 'saved', 'kind': 'create', 'description': '메모 반복 생성'})
        elif self.invalid == 'outside_dependency':
            goals[0]['depends_on'] = ['independent']
        elif self.invalid == 'cycle':
            goals[0]['depends_on'] = ['g2']
        return {'goals': goals, 'target_behavior': 'preserve'}


async def before_revision(planner):
    backend, saver = FixtureBackendClient(), MemorySaver()
    backend.todos = {'a': {'id': 'a', 'title': '과제 알파', 'type': 'TODO'}}
    create = await invoke(planner, backend, saver)
    update = await invoke(planner, backend, saver,
        resume={'interruptId': create.metadata['interruptId'], 'approved': True})
    assert update.status == 'awaiting_approval', update.answer
    return backend, saver, update


@pytest.mark.asyncio
async def test_intent_revision_replans_dependents_but_not_completed_or_independent_goals():
    planner = RevisionPlanner()
    backend, saver, update = await before_revision(planner)
    revised = await invoke(planner, backend, saver, resume={
        'interruptId': update.metadata['interruptId'],
        'intentChange': '제목 수정 말고 삭제하고 남은 Todo를 확인해줘',
    })
    assert revised.status == 'awaiting_approval', revised.answer
    assert revised.metadata['pendingAction']['operation'] == 'delete'
    assert {g['id'] for g in planner.revision_context['affected_goals']} == {'g1', 'g2'}
    assert [g['id'] for g in planner.revision_context['completed_goals']] == ['saved']
    assert planner.revision_context['confirmed_target']['value']['id'] == 'a'
    assert backend.todos['a']['title'] == '과제 알파'
    final = await invoke(planner, backend, saver,
        resume={'interruptId': revised.metadata['interruptId'], 'approved': True})
    assert final.status == 'completed', final.answer
    assert 'a' not in backend.todos
    assert sum(item['title'] == '저장한 메모' for item in backend.todos.values()) == 1
    goals = {g['id']: g for g in final.metadata['goals']}
    assert goals['g2']['description'] == '삭제 후 남은 Todo 확인'
    assert goals['independent']['description'] == '공지 확인'
    assert planner.goal_calls == 1
    assert [c['operation'] for c in backend.calls if c['tool'] == 'todo_mutation'] == ['create', 'delete']


@pytest.mark.asyncio
@pytest.mark.parametrize('invalid', ['omission', 'completed', 'outside_dependency', 'cycle'])
async def test_invalid_revision_cannot_replace_any_goal_or_consume_approval(invalid):
    planner = RevisionPlanner(invalid)
    backend, saver, update = await before_revision(planner)
    before = deepcopy(backend.todos)
    response = await invoke(planner, backend, saver, resume={
        'interruptId': update.metadata['interruptId'], 'intentChange': '수정 말고 삭제해',
    })
    assert response.status == 'awaiting_approval', response.answer
    assert response.metadata['pendingAction'] == update.metadata['pendingAction']
    assert not any(e['type'] == 'intent_changed' for e in response.metadata['events'])
    assert backend.todos == before


@pytest.mark.asyncio
async def test_reselect_cannot_bypass_new_user_selection_with_an_old_fact_target():
    class Planner(ScriptedPlanner):
        async def revise(self, question, **context):
            return {'goals': [{'id': 'g1', 'kind': 'delete', 'description': question}],
                    'target_behavior': 'reselect'}

    backend, saver = FixtureBackendClient(), MemorySaver()
    backend.todos = {'a': {'id': 'a', 'title': '과제 알파', 'type': 'TODO'},
                     'b': {'id': 'b', 'title': '과제 베타', 'type': 'TODO'}}
    planner = Planner('delete', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제'},
        {'kind': 'delete_todo', 'goal_id': 'g1'},
        lambda c: {'kind': 'delete_todo', 'goal_id': 'g1', 'target': {'ref': next(
            ref for ref, fact in c['facts'].items() if fact['kind'] == 'todo' and fact['value']['id'] == 'b')}},
    ])
    choices = await invoke(planner, backend, saver)
    first = await invoke(planner, backend, saver, resume={
        'interruptId': choices.metadata['interruptId'], 'selection': 1})
    changed = await invoke(planner, backend, saver, resume={
        'interruptId': first.metadata['interruptId'], 'intentChange': '다른 과제를 삭제할래'})
    assert changed.status == 'needs_input', changed.answer
    assert changed.metadata['missingFields'] == ['query']
    final_approval = await invoke(planner, backend, saver, resume={
        'interruptId': changed.metadata['interruptId'], 'fields': {'query': '베타'}})
    assert final_approval.status == 'awaiting_approval', final_approval.answer
    assert final_approval.metadata['pendingAction']['args']['itemId'] == 'b'
    assert set(backend.todos) == {'a', 'b'}


@pytest.mark.asyncio
@pytest.mark.parametrize('identity_changed', [False, True])
async def test_same_conditional_target_remains_valid_after_revised_goal_fresh_lookup(identity_changed):
    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            return GoalPlan(goals=[{'id': 'g1', 'kind': 'update', 'description': '있으면 수정',
                'condition': {'kind': 'target_exists', 'query': '과제 알파'}}])

        async def revise(self, question, **context):
            return {'goals': [{'id': 'g1', 'kind': 'delete', 'description': question,
                'condition': {'kind': 'target_exists', 'query': '과제 알파'}}], 'target_behavior': 'preserve'}

    backend, saver = FixtureBackendClient(), MemorySaver()
    backend.todos = {'a': {'id': 'a', 'title': '과제 알파', 'type': 'TODO'}}
    planner = Planner('update', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제 알파'},
        {'kind': 'update_todo', 'goal_id': 'g1', 'title': '제목 수정'},
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제 알파'},
        {'kind': 'delete_todo', 'goal_id': 'g1'},
    ])
    first = await invoke(planner, backend, saver)
    assert first.status == 'awaiting_approval', first.answer
    if identity_changed:
        backend.todos = {'b': {'id': 'b', 'title': '과제 알파', 'type': 'TODO'}}
    revised = await invoke(planner, backend, saver, resume={
        'interruptId': first.metadata['interruptId'], 'intentChange': '같은 Todo를 삭제해'})
    if identity_changed:
        assert revised.status == 'error'
        assert set(backend.todos) == {'b'}
        assert not any(c['tool'] == 'todo_mutation' for c in backend.calls)
        return
    assert revised.status == 'awaiting_approval', revised.answer
    assert revised.metadata['pendingAction']['args']['itemId'] == 'a'
    assert backend.todos['a']['title'] == '과제 알파'
    final = await invoke(planner, backend, saver,
        resume={'interruptId': revised.metadata['interruptId'], 'approved': True})
    assert final.status == 'completed', final.answer
    assert not backend.todos
