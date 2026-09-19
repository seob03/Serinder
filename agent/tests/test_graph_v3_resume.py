import asyncio
from copy import deepcopy
from datetime import datetime

import pytest
from langgraph.checkpoint.memory import MemorySaver

from test_graph_v3_execution import ScriptedPlanner, FixtureBackendClient, invoke, ref_of


@pytest.mark.asyncio
async def test_concurrent_approval_consumes_interrupt_once():
    planner = ScriptedPlanner('create', [{'kind': 'create_todo', 'goal_id': 'g1', 'title': '한 번만'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    reply = {'interruptId': first.metadata['interruptId'], 'approved': True}
    responses = await asyncio.gather(*(invoke(planner, backend, saver, resume=reply) for _ in range(2)))
    assert sorted(r.status for r in responses) == ['completed', 'error']
    assert sum(t['title'] == '한 번만' for t in backend.todos.values()) == 1


@pytest.mark.asyncio
async def test_other_owner_or_thread_cannot_resume_approval():
    from serinder_agent.graph_v3 import run_agent_v3
    planner = ScriptedPlanner('create', [{'kind': 'create_todo', 'goal_id': 'g1', 'title': '소유자'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    before = deepcopy(backend.todos)
    reply = {'interruptId': first.metadata['interruptId'], 'approved': True}
    owner_response = await run_agent_v3('', 'other-user', backend, planner=planner, checkpointer=saver, thread_id='v3-test', resume=reply)
    thread_response = await invoke(planner, backend, saver, thread='another', resume=reply)
    assert owner_response.status == thread_response.status == 'error'
    assert backend.todos == before


@pytest.mark.asyncio
@pytest.mark.parametrize('reply,status', [({'approved': True}, 'completed'), ({'cancel': True}, 'cancelled')])
async def test_new_question_returns_pending_approval_for_recovery(reply, status):
    planner = ScriptedPlanner('create', [{'kind': 'create_todo', 'goal_id': 'g1', 'title': '원래 작업'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    second = await invoke(planner, backend, saver, question='다른 걸 만들어줘')
    assert second.status == 'awaiting_approval'
    assert second.metadata['interruptId'] == first.metadata['interruptId']
    assert second.metadata['pendingAction'] == first.metadata['pendingAction']
    assert second.answer != first.answer
    approved = await invoke(planner, backend, saver, resume={'interruptId': second.metadata['interruptId'], **reply})
    assert approved.status == status
    assert sum(t['title'] == '원래 작업' for t in backend.todos.values()) == (status == 'completed')
    assert planner.goal_calls == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('reply,status', [({'approved': True}, 'completed'), ({'cancel': True}, 'cancelled')])
async def test_stale_field_token_returns_current_approval_then_accepts_current_reply(reply, status):
    planner = ScriptedPlanner('create', [{'kind': 'create_todo', 'goal_id': 'g1'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    before = deepcopy(backend.todos)
    fields = await invoke(planner, backend, saver)
    approval = await invoke(planner, backend, saver, resume={
        'interruptId': fields.metadata['interruptId'], 'fields': {'title': '확정 제목'},
    })
    recovered = await invoke(planner, backend, saver, resume={
        'interruptId': fields.metadata['interruptId'], 'fields': {'title': '오래된 제목'},
    })
    assert recovered.status == 'awaiting_approval', recovered.answer
    assert recovered.metadata['interruptId'] == approval.metadata['interruptId']
    assert recovered.metadata['pendingAction'] == approval.metadata['pendingAction']
    assert recovered.answer != approval.answer
    assert backend.todos == before
    final = await invoke(planner, backend, saver, resume={
        'interruptId': recovered.metadata['interruptId'], **reply,
    })
    assert final.status == status, final.answer
    assert sum(t['title'] == '확정 제목' for t in backend.todos.values()) == (status == 'completed')
    assert not any(t['title'] == '오래된 제목' for t in backend.todos.values())
    replay = await invoke(planner, backend, saver, resume={
        'interruptId': recovered.metadata['interruptId'], 'approved': True,
    })
    assert replay.status == 'error'
    assert planner.goal_calls == 1


@pytest.mark.asyncio
async def test_foreign_token_returns_only_requested_threads_own_pending_without_consuming_it():
    planner = ScriptedPlanner('create', [
        {'kind': 'create_todo', 'goal_id': 'g1', 'title': '첫 방'},
        {'kind': 'create_todo', 'goal_id': 'g1', 'title': '둘째 방'},
    ])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver, thread='first')
    second = await invoke(planner, backend, saver, thread='second')
    rejected = await invoke(planner, backend, saver, thread='second', resume={
        'interruptId': first.metadata['interruptId'], 'approved': True,
    })
    assert rejected.status == 'awaiting_approval'
    assert rejected.metadata['inputRejected'] is True
    assert rejected.metadata['interruptId'] == second.metadata['interruptId']
    assert rejected.metadata['pendingAction'] == second.metadata['pendingAction']
    assert not any(t['title'] in ('첫 방', '둘째 방') for t in backend.todos.values())
    cancelled = await invoke(planner, backend, saver, thread='second', resume={
        'interruptId': second.metadata['interruptId'], 'cancel': True,
    })
    assert cancelled.status == 'cancelled'


@pytest.mark.asyncio
@pytest.mark.parametrize('reply', [{'approved': True}, {'interruptId': None, 'approved': True}, '승인'])
async def test_malformed_resume_returns_own_current_pending_without_writing(reply):
    planner = ScriptedPlanner('create', [{'kind': 'create_todo', 'goal_id': 'g1', 'title': '명시적 승인 필요'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    before = deepcopy(backend.todos)
    pending = await invoke(planner, backend, saver)
    rejected = await invoke(planner, backend, saver, resume=reply)
    assert rejected.status == 'awaiting_approval', rejected.answer
    assert rejected.metadata['inputRejected'] is True
    assert rejected.metadata['interruptId'] == pending.metadata['interruptId']
    assert rejected.metadata['pendingAction'] == pending.metadata['pendingAction']
    assert backend.todos == before
    final = await invoke(planner, backend, saver, resume={
        'interruptId': rejected.metadata['interruptId'], 'cancel': True,
    })
    assert final.status == 'cancelled'


@pytest.mark.asyncio
async def test_consumed_approval_does_not_approve_next_goal_but_returns_current_pending():
    from serinder_agent.v3.models import GoalPlan

    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            return GoalPlan(goals=[
                {'id': 'g1', 'kind': 'create', 'description': '첫 Todo'},
                {'id': 'g2', 'kind': 'create', 'description': '둘째 Todo'},
            ])

    planner = Planner('create', [
        {'kind': 'create_todo', 'goal_id': 'g1', 'title': '첫 Todo'},
        {'kind': 'create_todo', 'goal_id': 'g2', 'title': '둘째 Todo'},
    ])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    reply = {'interruptId': first.metadata['interruptId'], 'approved': True}
    second = await invoke(planner, backend, saver, resume=reply)
    replay = await invoke(planner, backend, saver, resume=reply)
    assert replay.status == 'awaiting_approval', replay.answer
    assert replay.metadata['inputRejected'] is True
    assert replay.metadata['interruptId'] == second.metadata['interruptId']
    assert sum(t['title'] == '첫 Todo' for t in backend.todos.values()) == 1
    assert not any(t['title'] == '둘째 Todo' for t in backend.todos.values())
    final = await invoke(planner, backend, saver, resume={
        'interruptId': replay.metadata['interruptId'], 'approved': True,
    })
    assert final.status == 'completed', final.answer
    assert sum(t['title'] == '둘째 Todo' for t in backend.todos.values()) == 1


@pytest.mark.asyncio
async def test_none_of_candidates_can_requery_without_replanning_goals():
    planner = ScriptedPlanner('delete', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제'},
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'rule': 'user', 'candidates': [
            {'ref': k} for k, v in c['facts'].items() if v['kind'] == 'todo']},
        lambda c: {'kind': 'delete_todo', 'goal_id': 'g1', 'target': {'ref': c['candidates']['g1'][0]}},
    ])
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    first = await invoke(planner, backend, saver)
    assert first.metadata['pendingKind'] == 'selection'
    response = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'requery': '운영체제'})
    assert any(e['type'] == 'search_changed' for e in response.metadata['events'])
    assert planner.goal_calls == 1
    assert response.status in ('awaiting_approval', 'needs_input')


@pytest.mark.asyncio
async def test_target_missing_asks_search_words_not_backend_id():
    planner = ScriptedPlanner('delete', [{'kind': 'delete_todo', 'goal_id': 'g1'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    assert first.metadata['missingFields'] == ['query']
    response = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'fields': {'query': '운영체제'}})
    if response.metadata.get('pendingKind') == 'selection':
        response = await invoke(planner, backend, saver, resume={'interruptId': response.metadata['interruptId'], 'selection': 1})
    assert response.status == 'awaiting_approval'
    assert '운영체제' in response.answer
    assert planner.goal_calls == 1


@pytest.mark.asyncio
async def test_explicit_requery_can_repeat_same_search_after_external_change():
    planner = ScriptedPlanner('delete', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제'},
        {'kind': 'delete_todo', 'goal_id': 'g1'},
    ])
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    first = await invoke(planner, backend, saver)
    assert first.metadata['pendingKind'] == 'selection'
    response = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'requery': '과제'})
    assert response.status == 'needs_input', response.answer
    assert response.metadata['pendingKind'] == 'selection'
    assert not any(e['type'] == 'proposal_rejected' for e in response.metadata['events'])
