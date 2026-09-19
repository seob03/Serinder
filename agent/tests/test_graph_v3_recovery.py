from copy import deepcopy

import pytest
from langgraph.checkpoint.memory import MemorySaver

from test_graph_v3_execution import ScriptedPlanner, FixtureBackendClient, invoke, ref_of


@pytest.mark.asyncio
async def test_read_timeout_repair_preserves_goals_and_stops_at_limit():
    backend = FixtureBackendClient()
    original = backend.get_notice_list
    count = 0
    async def flaky(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 1:
            raise TimeoutError('temporary read timeout')
        return await original(*args, **kwargs)
    backend.get_notice_list = flaky
    planner = ScriptedPlanner('read', [
        {'kind': 'list_notices', 'goal_id': 'g1'},
        {'kind': 'list_notices', 'goal_id': 'g1'},
        lambda c: {'kind': 'answer', 'goal_id': 'g1', 'evidence': [{'ref': ref_of(c, 'notice')}]},
    ])
    response = await invoke(planner, backend, MemorySaver())
    assert response.status == 'completed'
    assert count == 2
    assert planner.goal_calls == 1


@pytest.mark.asyncio
async def test_repeated_invalid_proposals_stop_without_writes():
    planner = ScriptedPlanner('read', [{'kind': 'list_notices', 'goal_id': 'g1', 'args': {}}] * 4)
    backend = FixtureBackendClient()
    before = deepcopy(backend.todos)
    response = await invoke(planner, backend, MemorySaver())
    assert response.status == 'error'
    assert sum(e['type'] == 'proposal_rejected' for e in response.metadata['events']) == 3
    assert backend.todos == before


@pytest.mark.asyncio
async def test_invalid_initial_goal_plan_is_retried_with_feedback():
    from serinder_agent.v3.models import GoalPlan, parse_action

    class RepairingPlanner:
        def __init__(self):
            self.feedback = []

        async def goals(self, question, **kwargs):
            self.feedback.append(kwargs.get('feedback'))
            if len(self.feedback) == 1:
                return {'goals': []}
            return GoalPlan(goals=[{
                'id': 'notices', 'kind': 'read', 'description': '공지 조회',
                'completion': {'evidence': 'notices'},
            }])

        async def next_action(self, context):
            return parse_action({'kind': 'list_notices', 'goal_id': 'notices'})

    planner = RepairingPlanner()
    response = await invoke(planner, FixtureBackendClient(), MemorySaver(),
                            thread='goal-plan-repair')

    assert response.status == 'completed', response.answer
    assert planner.feedback[0] is None
    assert planner.feedback[1]
    rejected = [e for e in response.metadata['events'] if e['type'] == 'goal_plan_rejected']
    assert len(rejected) == 1 and rejected[0]['attempt'] == 1


@pytest.mark.asyncio
async def test_create_success_then_place_failure_is_partial_and_never_recreates():
    from serinder_agent.v3.models import GoalPlan
    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            self.goal_calls += 1
            return GoalPlan(goals=[
                {'id': 'g1', 'kind': 'create', 'description': '새 과제 생성'},
                {'id': 'g2', 'kind': 'place', 'description': '새 과제 배치', 'depends_on': ['g1']},
            ])
    class Backend(FixtureBackendClient):
        async def mutate_schedule(self, *args, **kwargs):
            raise TimeoutError('response lost')
    planner = Planner('create', [
        {'kind': 'create_todo', 'goal_id': 'g1', 'title': '새 과제'},
        lambda c: {'kind': 'place_schedule', 'goal_id': 'g2', 'target': {'ref': ref_of(c, 'todo')}, 'start': '2026-09-10T14:00:00+09:00', 'duration': 30},
    ])
    backend, saver = Backend(), MemorySaver()
    first = await invoke(planner, backend, saver)
    second = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'approved': True})
    assert second.status == 'awaiting_approval'
    token = second.metadata['interruptId']
    final = await invoke(planner, backend, saver, resume={'interruptId': token, 'approved': True})
    assert final.status == 'error'
    assert final.metadata['executionStatus'] in ('partial', 'unknown')
    assert '새 과제' in final.answer
    assert sum(t['title'] == '새 과제' for t in backend.todos.values()) == 1
    duplicate = await invoke(planner, backend, saver, resume={'interruptId': token, 'approved': True})
    assert duplicate.status == 'error'
    assert sum(t['title'] == '새 과제' for t in backend.todos.values()) == 1


@pytest.mark.asyncio
async def test_stale_approval_invalidates_selected_ref_and_requires_new_search():
    planner = ScriptedPlanner('delete', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '운영체제'},
        {'kind': 'delete_todo', 'goal_id': 'g1'},
        lambda c: {'kind': 'delete_todo', 'goal_id': 'g1', 'target': {'ref': ref_of(c, 'todo')}},
    ])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    if first.metadata.get('pendingKind') == 'selection':
        first = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'selection': 1})
    target = first.metadata['pendingAction']['args']['itemId']
    backend.todos[target]['title'] = '다른 기기에서 수정된 제목'
    response = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'approved': True})
    assert target in backend.todos
    assert any(e['type'] == 'proposal_rejected' and 'invalidated reference' in e['reason']
               for e in response.metadata['events'])


@pytest.mark.asyncio
async def test_unsupported_goal_does_not_block_independent_supported_read():
    from serinder_agent.v3.models import GoalPlan
    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            return GoalPlan(goals=[
                {'id': 'flight', 'kind': 'unsupported', 'description': '비행기 결제'},
                {'id': 'g1', 'kind': 'read', 'description': '공지 조회'},
            ])
    planner = Planner('read', [
        {'kind': 'list_notices', 'goal_id': 'g1'},
        lambda c: {'kind': 'answer', 'goal_id': 'g1', 'evidence': [{'ref': ref_of(c, 'notice')}]},
    ])
    response = await invoke(planner, FixtureBackendClient(), MemorySaver())
    assert response.status == 'error'
    assert response.metadata['executionStatus'] == 'partial'
    assert '폭력예방' in response.answer


@pytest.mark.asyncio
async def test_failed_predecessor_blocks_dependent_writes():
    from serinder_agent.v3.models import GoalPlan
    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            return GoalPlan(goals=[
                {'id': 'source', 'kind': 'unsupported', 'description': '지원하지 않는 자료'},
                {'id': 'g1', 'kind': 'create', 'description': '그 자료로 생성', 'depends_on': ['source']},
            ])
    planner = Planner('create', [{'kind': 'create_todo', 'goal_id': 'g1', 'title': '근거 없음'}])
    backend = FixtureBackendClient()
    before = deepcopy(backend.todos)
    response = await invoke(planner, backend, MemorySaver())
    assert response.status == 'error'
    assert response.metadata['executionStatus'] == 'failed'
    assert not any(event['type'] == 'awaiting_approval' for event in response.metadata['events'])
    assert backend.todos == before


@pytest.mark.asyncio
async def test_stale_slot_is_rejected_even_with_fresh_target_then_reanalyzed():
    period = {'kind': 'explicit', 'date': '2026-09-10'}
    stale_slot = None
    target_id = None

    def target(context):
        return next(ref for ref, fact in reversed(list(context['facts'].items()))
                    if fact['kind'] == 'todo' and (target_id is None or fact['value']['id'] == target_id))

    class Planner(ScriptedPlanner):
        refreshed_context = None

        async def next_action(self, context):
            from serinder_agent.v3.prompts import context_data
            visible_context = context_data(context)
            if stale_slot is not None and any(e['type'] == 'write_verified' for e in context['events']):
                self.refreshed_context = deepcopy(visible_context)
            return await super().next_action(visible_context)

    planner = Planner('place', [
        {'kind': 'list_planner', 'goal_id': 'g1', 'period': period},
        lambda c: {'kind': 'analyze_schedule', 'goal_id': 'g1', 'period': period,
                   'planner': {'ref': ref_of(c, 'planner')}},
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'candidates': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == 'slot']},
        lambda c: {'kind': 'place_schedule', 'goal_id': 'g1', 'target': {'ref': target(c)},
                   'start': {'ref': c['selected_facts']['g1']['slot'], 'field': 'start'}, 'duration': 30},
        {'kind': 'list_planner', 'goal_id': 'g1', 'period': period},
        lambda c: {'kind': 'place_schedule', 'goal_id': 'g1', 'target': {'ref': target(c)},
                   'start': {'ref': stale_slot, 'field': 'start'}, 'duration': 30},
        lambda c: {'kind': 'analyze_schedule', 'goal_id': 'g1', 'period': period,
                   'planner': {'ref': ref_of(c, 'planner', -1)}},
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'rule': 'earliest', 'candidates': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == 'slot']},
        lambda c: {'kind': 'place_schedule', 'goal_id': 'g1', 'target': {'ref': target(c)},
                   'start': {'ref': c['selected_facts']['g1']['slot'], 'field': 'start'}, 'duration': 30},
    ])
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    original_planner = backend.get_planner_items
    extra = []

    async def planner_with_external_event(*args, **kwargs):
        result = await original_planner(*args, **kwargs)
        result['scheduled'].extend(deepcopy(extra))
        return result

    backend.get_planner_items = planner_with_external_event
    first = await invoke(planner, backend, saver)
    assert first.metadata['pendingKind'] == 'selection', first.answer
    stale_slot = ref_of({'facts': first.metadata['facts']}, 'slot')
    approval = await invoke(planner, backend, saver, resume={
        'interruptId': first.metadata['interruptId'], 'selection': 1,
    })
    assert approval.status == 'awaiting_approval', approval.answer
    target_id = approval.metadata['pendingAction']['args']['todoId']
    assert approval.metadata['pendingAction']['args']['start'] == '2026-09-10T08:00:00+09:00'
    before = deepcopy(backend.todos)
    extra.append({'id': 'external', 'type': 'IMPORTED_EVENT', 'title': '새로 겹친 일정',
                  'startsAt': '2026-09-10T08:00:00+09:00', 'endsAt': '2026-09-10T09:00:00+09:00'})
    refreshed = await invoke(planner, backend, saver, resume={
        'interruptId': approval.metadata['interruptId'], 'approved': True,
    })
    assert refreshed.status == 'awaiting_approval', refreshed.answer
    assert any(e['type'] == 'proposal_rejected' and stale_slot in e['reason']
               for e in refreshed.metadata['events'])
    assert stale_slot not in planner.refreshed_context['facts']
    assert refreshed.metadata['pendingAction']['args']['start'] >= '2026-09-10T09:00:00+09:00'
    assert backend.todos == before
    final = await invoke(planner, backend, saver, resume={
        'interruptId': refreshed.metadata['interruptId'], 'approved': True,
    })
    assert final.status == 'completed', final.answer
    assert backend.todos[target_id]['startsAt'] >= '2026-09-10T09:00:00+09:00'


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['get', 'reserve', 'reserve_after_commit', 'finish'])
async def test_journal_failure_terminates_checkpoint_preserves_progress_and_never_retries(failure, monkeypatch):
    import sqlite3
    from contextlib import closing
    from serinder_agent.chat_store import owner_key_from_cookie
    from serinder_agent.v3.journal import MutationJournal
    from serinder_agent.v3.models import GoalPlan

    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            self.goal_calls += 1
            if question == '새 조회':
                return GoalPlan(goals=[{'id': 'read', 'kind': 'read', 'description': question}])
            return GoalPlan(goals=[
                {'id': 'g1', 'kind': 'create', 'description': '먼저 저장'},
                {'id': 'g2', 'kind': 'create', 'description': '두 번째 저장', 'depends_on': ['g1']},
            ])

    planner = Planner('create', [
        {'kind': 'create_todo', 'goal_id': 'g1', 'title': '먼저 저장'},
        {'kind': 'create_todo', 'goal_id': 'g2', 'title': '두 번째 저장'},
        {'kind': 'list_notices', 'goal_id': 'read'},
        lambda c: {'kind': 'answer', 'goal_id': 'read', 'evidence': [{'ref': ref_of(c, 'notice')}]},
    ])
    backend, saver = FixtureBackendClient(), MemorySaver()
    with closing(MutationJournal(':memory:')) as journal:
        method = 'reserve' if failure == 'reserve_after_commit' else failure
        original = getattr(journal, method)
        original_get = journal.get

        def broken(*args, **kwargs):
            if args[3] == 'g2:create':
                if failure == 'reserve_after_commit':
                    original(*args, **kwargs)
                raise sqlite3.OperationalError('private database failure detail')
            return original(*args, **kwargs)

        monkeypatch.setattr(journal, method, broken)
        first = await invoke(planner, backend, saver, journal=journal)
        second = await invoke(planner, backend, saver, journal=journal, resume={
            'interruptId': first.metadata['interruptId'], 'approved': True,
        })
        assert second.status == 'awaiting_approval', second.answer
        token = second.metadata['interruptId']
        final = await invoke(planner, backend, saver, journal=journal, resume={
            'interruptId': token, 'approved': True,
        })
        assert final.status == 'error'
        assert '먼저 저장' in final.answer
        assert 'private database failure detail' not in final.answer
        assert final.metadata['executionStatus'] == 'unknown'
        assert any(result['goalId'] == 'g1' for result in final.data['results'])
        assert sum(t['title'] == '먼저 저장' for t in backend.todos.values()) == 1
        second_count = 1 if failure == 'finish' else 0
        assert sum(t['title'] == '두 번째 저장' for t in backend.todos.values()) == second_count
        owner = owner_key_from_cookie('fixture-session')
        identity = (owner, 'v3-test', first.metadata['runId'])
        assert original_get(*identity, 'g1:create')['status'] == 'succeeded'
        reservation = original_get(*identity, 'g2:create')
        if failure in ('reserve_after_commit', 'finish'):
            assert reservation['status'] == 'reserved'
        else:
            assert reservation is None
        replay = await invoke(planner, backend, saver, journal=journal, resume={
            'interruptId': token, 'approved': True,
        })
        assert replay.status == 'error'
        assert sum(t['title'] == '두 번째 저장' for t in backend.todos.values()) == second_count
        # Terminal state must release the room for a new, independent request.
        following = await invoke(planner, backend, saver, journal=journal, question='새 조회')
        assert following.status == 'completed', following.answer
        assert sum(t['title'] == '두 번째 저장' for t in backend.todos.values()) == second_count
