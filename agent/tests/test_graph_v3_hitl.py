from copy import deepcopy

import pytest
from langgraph.checkpoint.memory import MemorySaver

from test_graph_v3_execution import ScriptedPlanner, FixtureBackendClient, invoke, ref_of


@pytest.mark.asyncio
@pytest.mark.parametrize(('reply', 'expected'), [('60분', 60), ('1시간', 60), ('1시간 30분', 90)])
async def test_duration_text_fills_the_pending_slot_without_a_model_call(reply, expected):
    class Planner(ScriptedPlanner):
        async def interpret(self, reply, pending, context):
            pytest.fail('unambiguous duration input must not require a model call')

    planner = Planner('place', [{'kind': 'place_schedule', 'goal_id': 'g1'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver, thread=f'duration-{expected}-{reply}')
    assert first.metadata['missingFields'] == ['query']
    first = await invoke(planner, backend, saver, thread=f'duration-{expected}-{reply}', resume={
        'interruptId': first.metadata['interruptId'], 'fields': {'query': '운영체제'},
    })
    if first.metadata.get('pendingKind') == 'selection':
        first = await invoke(planner, backend, saver, thread=f'duration-{expected}-{reply}', resume={
            'interruptId': first.metadata['interruptId'], 'selection': 1,
        })
    assert first.metadata['missingFields'] == ['start', 'duration']
    second = await invoke(planner, backend, saver, thread=f'duration-{expected}-{reply}', resume={
        'interruptId': first.metadata['interruptId'],
        'fields': {'start': '2026-09-20T12:00:00+09:00'},
    })
    assert second.metadata['missingFields'] == ['duration']
    approval = await invoke(planner, backend, saver, thread=f'duration-{expected}-{reply}', resume={
        'interruptId': second.metadata['interruptId'], 'text': reply,
    })

    assert approval.status == 'awaiting_approval', approval.answer
    assert approval.metadata['pendingAction']['args']['duration'] == expected


@pytest.mark.asyncio
async def test_full_sentence_time_correction_is_not_used_as_a_pending_search_query():
    class Planner(ScriptedPlanner):
        revised_question = None

        async def interpret(self, reply, pending, context):
            return {'mode': 'fields', 'fields': {'query': '삼성전자 미팅'}}

        async def revise(self, question, **context):
            self.revised_question = question
            return await super().revise(question, **context)

    planner = Planner('place', [{'kind': 'place_schedule', 'goal_id': 'g1'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver, thread='full-sentence-correction')
    response = await invoke(planner, backend, saver, thread='full-sentence-correction', resume={
        'interruptId': first.metadata['interruptId'],
        'text': '아니 내일 오후 10시에 삼성전자 미팅이야',
    })

    assert planner.revised_question == '아니 내일 오후 10시에 삼성전자 미팅이야'
    assert not any(event['type'] == 'search_changed' for event in response.metadata['events'])


@pytest.mark.asyncio
async def test_time_correction_replaces_a_batched_approval_before_any_write():
    class Planner:
        @staticmethod
        def schedule(hour):
            return {
                'target_intent': 'new', 'title': '삼성전자 미팅',
                'start': f'2026-09-20T{hour:02d}:00:00+09:00',
                'duration': 60, 'duration_source': 'default',
            }

        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            schedule = self.schedule(12)
            return GoalPlan(goals=[
                {'id': 'create', 'kind': 'create', 'description': '삼성전자 미팅 생성',
                 'schedule': schedule},
                {'id': 'place', 'kind': 'place', 'description': '삼성전자 미팅 배치',
                 'depends_on': ['create'], 'schedule': schedule},
            ])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if 'create' not in context['done']:
                return parse_action({'kind': 'create_todo', 'goal_id': 'create'})
            return parse_action({'kind': 'place_schedule', 'goal_id': 'place'})

        async def revise(self, question, **context):
            schedule = self.schedule(22)
            return {'goals': [
                {'id': 'create', 'kind': 'create', 'description': '삼성전자 미팅 생성',
                 'schedule': schedule},
                {'id': 'place', 'kind': 'place', 'description': '삼성전자 미팅 배치',
                 'depends_on': ['create'], 'schedule': schedule},
            ], 'target_behavior': 'reselect'}

        async def interpret(self, text, pending, context):
            return {'mode': 'intent_change'}

    planner, backend, saver = Planner(), FixtureBackendClient(), MemorySaver()
    first = await invoke(
        planner, backend, saver, thread='batched-time-correction',
        question='내일 오후 12시에 삼성전자 미팅 있어. 일정 잡아줘',
    )
    assert first.status == 'awaiting_approval', first.answer
    assert '12:00–13:00' in first.answer

    revised = await invoke(planner, backend, saver, thread='batched-time-correction', resume={
        'interruptId': first.metadata['interruptId'],
        'text': '아니 내일 오후 10시에 삼성전자 미팅이야',
    })
    assert revised.status == 'awaiting_approval', revised.answer
    assert revised.metadata['interruptId'] != first.metadata['interruptId']
    assert '22:00–23:00' in revised.answer
    assert '12:00–13:00' not in revised.answer
    assert not any(call['tool'] in {'todo_mutation', 'schedule_mutation'} for call in backend.calls)

    completed = await invoke(planner, backend, saver, thread='batched-time-correction', resume={
        'interruptId': revised.metadata['interruptId'], 'approved': True,
    })
    assert completed.status == 'completed', (completed.answer, backend.calls, completed.metadata['events'])
    created = [item for item in backend.todos.values() if item.get('title') == '삼성전자 미팅']
    assert len(created) == 1
    assert created[0]['startsAt'] == '2026-09-20T22:00:00+09:00'
    assert not any(call.get('args', {}).get('start') == '2026-09-20T12:00:00+09:00'
                   for call in backend.calls)


@pytest.mark.asyncio
async def test_invalid_duration_never_exposes_pydantic_details_in_waiting_response():
    planner = ScriptedPlanner('place', [{'kind': 'place_schedule', 'goal_id': 'g1'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver, thread='duration-public-error')
    response = await invoke(planner, backend, saver, thread='duration-public-error', resume={
        'interruptId': first.metadata['interruptId'], 'fields': {'query': '운영체제'},
    })
    if response.metadata.get('pendingKind') == 'selection':
        response = await invoke(planner, backend, saver, thread='duration-public-error', resume={
            'interruptId': response.metadata['interruptId'], 'selection': 1,
        })
    invalid = await invoke(planner, backend, saver, thread='duration-public-error', resume={
        'interruptId': response.metadata['interruptId'],
        'fields': {'start': '2026-09-20T12:00:00+09:00', 'duration': '한참'},
    })

    assert invalid.status == 'needs_input', invalid.answer
    assert '30분 또는 1시간' in invalid.answer
    assert 'ValidationError' not in invalid.answer
    assert 'input_value' not in invalid.answer
    assert 'errors.pydantic.dev' not in invalid.answer


@pytest.mark.asyncio
async def test_selected_todo_survives_time_clarification():
    planner = ScriptedPlanner('move', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제'},
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'rule': 'user', 'candidates': [
            {'ref': key} for key, entry in c['facts'].items() if entry['kind'] == 'todo']},
        {'kind': 'move_schedule', 'goal_id': 'g1', 'duration': 30},
    ])
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    response = await invoke(planner, backend, saver)
    assert response.metadata['pendingKind'] == 'selection'
    expected_title = response.metadata['candidates'][1]['title']
    response = await invoke(planner, backend, saver, resume={'interruptId': response.metadata['interruptId'], 'selection': 2})
    assert response.metadata['missingFields'] == ['start']
    response = await invoke(planner, backend, saver, resume={'interruptId': response.metadata['interruptId'], 'fields': {'start': '2026-09-09T14:00:00+09:00'}})
    assert response.status == 'awaiting_approval'
    target_id = response.metadata['pendingAction']['args']['todoId']
    assert backend.todos[target_id]['title'] == expected_title
    response = await invoke(planner, backend, saver, resume={'interruptId': response.metadata['interruptId'], 'approved': True})
    assert response.status == 'completed'
    assert backend.todos[target_id]['startsAt'] == '2026-09-09T14:00:00+09:00'
    assert planner.goal_calls == 1


@pytest.mark.asyncio
async def test_selection_answer_uses_the_same_public_projection_as_candidate_metadata():
    planner = ScriptedPlanner('read', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제'},
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'rule': 'user', 'candidates': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == 'todo']},
    ])
    backend, saver = FixtureBackendClient(), MemorySaver()
    backend.todos = {
        'private-a': {'id': 'private-a', 'title': '과제 A', 'dueAt': '2026-09-30', 'completed': False},
        'private-b': {'id': 'private-b', 'title': '과제 B', 'dueAt': '2026-10-01', 'completed': False},
    }

    response = await invoke(planner, backend, saver)

    assert response.metadata['pendingKind'] == 'selection'
    assert all('id' not in candidate and 'dueAt' not in candidate
               for candidate in response.metadata['candidates'])
    assert 'private-a' not in response.answer
    assert 'private-b' not in response.answer
    assert '2026-09-30' not in response.answer
    assert '2026-10-01' not in response.answer


@pytest.mark.asyncio
async def test_verified_update_propagates_the_fresh_target_to_a_dependent_move():
    from serinder_agent.v3.models import GoalPlan

    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            self.goal_calls += 1
            return GoalPlan(goals=[
                {'id': 'update', 'kind': 'update', 'description': '과제 수정'},
                {'id': 'move', 'kind': 'move', 'description': '같은 과제 이동',
                 'depends_on': ['update']},
            ])

    planner = Planner('update', [
        {'kind': 'resolve_todo', 'goal_id': 'update', 'query': '원래 과제'},
        {'kind': 'update_todo', 'goal_id': 'update', 'title': '수정된 과제'},
        {'kind': 'move_schedule', 'goal_id': 'move',
         'start': '2026-09-10T14:00:00+09:00', 'duration': 30},
    ])
    backend, saver = FixtureBackendClient(), MemorySaver()
    backend.todos = {
        'target': {'id': 'target', 'title': '원래 과제', 'type': 'PERSONAL_TODO',
                   'startsAt': '2026-09-09T10:00:00+09:00',
                   'endsAt': '2026-09-09T10:30:00+09:00'},
    }

    update = await invoke(planner, backend, saver)
    assert update.status == 'awaiting_approval'
    move = await invoke(planner, backend, saver, resume={
        'interruptId': update.metadata['interruptId'], 'approved': True,
    })

    assert move.status == 'awaiting_approval', move.answer
    assert move.metadata['pendingAction']['operation'] == 'move'
    assert move.metadata['pendingAction']['args']['todoId'] == 'target'


@pytest.mark.asyncio
async def test_natural_text_can_fill_only_pending_slots():
    class Planner(ScriptedPlanner):
        async def interpret(self, reply, pending, context):
            return {'mode': 'fields', 'fields': {'title': reply}}
    planner = Planner('create', [{'kind': 'create_todo', 'goal_id': 'g1'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    response = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'text': '과제 준비'})
    assert response.status == 'awaiting_approval'
    assert response.metadata['pendingAction']['args']['title'] == '과제 준비'
    assert planner.goal_calls == 1


@pytest.mark.asyncio
async def test_unrequested_slot_cannot_modify_pending_creation():
    planner = ScriptedPlanner('create', [{'kind': 'create_todo', 'goal_id': 'g1', 'due_date': '2026-09-30'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    before = deepcopy(backend.todos)
    first = await invoke(planner, backend, saver)
    response = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'fields': {'title': 'x', 'due_date': '2026-09-29'}})
    assert response.status == 'needs_input'
    assert backend.todos == before


@pytest.mark.asyncio
async def test_approved_operation_changes_require_new_approval():
    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            if '삭제' in question:
                self.kind = 'delete'
            return await super().goals(question, **kwargs)

        async def revise(self, question, **context):
            plan = await self.goals(question, now=context['now'], history=context['history'])
            return {'goals': [g.model_dump() for g in plan.goals], 'target_behavior': 'preserve'}
    planner = Planner('move', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '운영체제'},
        lambda c: {'kind': 'move_schedule', 'goal_id': 'g1', 'target': {'ref': ref_of(c, 'todo')}, 'start': '2026-09-09T14:00:00+09:00', 'duration': 30},
        lambda c: {'kind': 'delete_todo', 'goal_id': 'g1', 'target': {'ref': ref_of(c, 'todo')}},
    ])
    backend, saver = FixtureBackendClient(), MemorySaver()
    before = deepcopy(backend.todos)
    first = await invoke(planner, backend, saver)
    if first.metadata.get('pendingKind') == 'selection':
        first = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'selection': 1})
    assert first.status == 'awaiting_approval'
    response = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'intentChange': '이동 말고 삭제해'})
    assert response.status == 'awaiting_approval'
    assert response.metadata['pendingAction']['operation'] == 'delete'
    assert response.metadata['interruptId'] != first.metadata['interruptId']
    assert backend.todos == before


@pytest.mark.asyncio
async def test_user_choice_overrides_unconfirmed_model_target_without_reproposal():
    planner = ScriptedPlanner('move', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제'},
        lambda c: {'kind': 'move_schedule', 'goal_id': 'g1', 'target': {'ref': ref_of(c, 'todo')},
                   'start': '2026-09-09T14:00:00+09:00', 'duration': 30},
    ])
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    first = await invoke(planner, backend, saver)
    title = first.metadata['candidates'][1]['title']
    response = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'selection': 2})
    assert response.status == 'awaiting_approval'
    assert title in response.answer
    assert not any(e['type'] == 'proposal_rejected' for e in response.metadata['events'])


@pytest.mark.asyncio
async def test_empty_required_input_cannot_restart_clarification_forever():
    planner = ScriptedPlanner('create', [{'kind': 'create_todo', 'goal_id': 'g1'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    second = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'fields': {'title': ''}})
    third = await invoke(planner, backend, saver, resume={'interruptId': second.metadata['interruptId'], 'fields': {'title': ''}})
    assert third.status == 'error'
    assert all(t['title'] != '' for t in backend.todos.values())


@pytest.mark.asyncio
async def test_equal_urgent_deadlines_ask_user_instead_of_arbitrary_todo():
    backend, saver = FixtureBackendClient(), MemorySaver()
    backend.todos = {
        'first': {'id': 'first', 'title': '과제 A', 'dueAt': '2026-09-09', 'completed': False},
        'second': {'id': 'second', 'title': '과제 B', 'dueAt': '2026-09-09', 'completed': False},
        'done': {'id': 'done', 'title': '끝난 과제', 'dueAt': '2026-09-08', 'completed': True},
    }
    planner = ScriptedPlanner('read', [
        {'kind': 'summarize_deadlines', 'goal_id': 'g1', 'period': {'kind': 'week', 'weekOffset': 0}},
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'rule': 'urgent', 'candidates': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == 'todo']},
    ])
    response = await invoke(planner, backend, saver)
    assert response.status == 'needs_input', response.answer
    assert [candidate['title'] for candidate in response.metadata['candidates']] == ['과제 A', '과제 B']


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['todo', 'notice', 'slot'])
async def test_confirmed_choice_cannot_be_replaced_by_model_singleton(kind):
    period = {'kind': 'explicit', 'date': '2026-09-10'}
    reads = {
        'todo': [{'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제'}],
        'notice': [{'kind': 'list_notices', 'goal_id': 'g1'}],
        'slot': [
            {'kind': 'list_planner', 'goal_id': 'g1', 'period': period},
            lambda c: {'kind': 'analyze_schedule', 'goal_id': 'g1', 'period': period,
                       'planner': {'ref': ref_of(c, 'planner')}},
        ],
    }
    planner = ScriptedPlanner('read', [
        *reads[kind],
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'candidates': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == kind]},
        # Reusing the same selection must not remove its user confirmation.
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'candidates': [{'ref': ref_of(c, kind)}]},
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'candidates': [{'ref': ref_of(c, kind, 1)}]},
        lambda c: {'kind': 'answer', 'goal_id': 'g1', 'evidence': [
            {'ref': c['selected_facts']['g1'][kind]}]},
    ])
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    first = await invoke(planner, backend, saver)
    assert first.metadata['pendingKind'] == 'selection', first.answer
    selected = ref_of({'facts': first.metadata['facts']}, kind)
    result = await invoke(planner, backend, saver, resume={
        'interruptId': first.metadata['interruptId'], 'selection': 1,
    })
    assert result.status == 'completed', result.answer
    assert any(event['type'] == 'proposal_rejected' for event in result.metadata['events'])
    choices = [event['ref'] for event in result.metadata['events'] if event['type'] == 'selected']
    assert choices and set(choices) == {selected}
    satisfied = next(event for event in result.metadata['events'] if event['type'] == 'goal_satisfied')
    assert satisfied['evidence'] == [selected]


@pytest.mark.asyncio
async def test_repeated_user_select_reuses_the_confirmed_choice_without_a_second_interrupt():
    planner = ScriptedPlanner('read', [
        {'kind': 'list_notices', 'goal_id': 'g1'},
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'rule': 'user', 'candidates': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == 'notice']},
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'rule': 'user', 'candidates': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == 'notice']},
        lambda c: {'kind': 'answer', 'goal_id': 'g1', 'evidence': [
            {'ref': c['selected_facts']['g1']['notice']}]},
    ])
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    first = await invoke(planner, backend, saver)
    assert first.metadata['pendingKind'] == 'selection'

    result = await invoke(planner, backend, saver, resume={
        'interruptId': first.metadata['interruptId'], 'selection': 1,
    })

    assert result.status == 'completed', result.answer
    selection_prompts = [event for event in result.metadata['events']
                         if event['type'] == 'needs_input' and event.get('pendingKind') == 'selection']
    assert len(selection_prompts) == 1


@pytest.mark.asyncio
async def test_intent_change_reselects_target_and_blocks_old_dependents_only():
    from serinder_agent.v3.models import GoalPlan

    class Planner(ScriptedPlanner):
        changed_context = None

        async def revise(self, question, **context):
            plan = await self.goals(question, now=context['now'], history=context['history'])
            active = {**plan.goals[0].model_dump(), 'id': context['active_goal_id']}
            others = [{**goal, 'kind': 'unsupported', 'description': '사용자 변경 후 후속 범위를 확인해야 합니다.'}
                      for goal in context['affected_goals'] if goal['id'] != context['active_goal_id']]
            return {'goals': [active, *others], 'target_behavior': 'reselect'}

        async def goals(self, question, **kwargs):
            self.goal_calls += 1
            if self.goal_calls > 1:
                return GoalPlan(goals=[{'id': 'replacement', 'kind': 'delete', 'description': question}])
            return GoalPlan(goals=[
                {'id': 'saved', 'kind': 'create', 'description': '기존 메모 생성'},
                {'id': 'independent', 'kind': 'read', 'description': '선택한 공지 확인'},
                {'id': 'g1', 'kind': 'delete', 'description': '선택한 과제 삭제'},
                {'id': 'dependent', 'kind': 'create', 'description': '원래 삭제 대상의 대체본 생성', 'depends_on': ['g1']},
                {'id': 'transitive', 'kind': 'place', 'description': '대체본 배치', 'depends_on': ['dependent']},
            ])

        async def next_action(self, context):
            if self.goal_calls == 2 and self.changed_context is None:
                self.changed_context = deepcopy(context)
            return await super().next_action(context)

    planner = Planner('delete', [
        {'kind': 'create_todo', 'goal_id': 'saved', 'title': '기존 메모'},
        {'kind': 'list_notices', 'goal_id': 'independent'},
        lambda c: {'kind': 'select', 'goal_id': 'independent', 'candidates': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == 'notice']},
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제'},
        {'kind': 'delete_todo', 'goal_id': 'g1'},
        {'kind': 'delete_todo', 'goal_id': 'g1'},
        {'kind': 'create_todo', 'goal_id': 'dependent', 'title': '실행하면 안 되는 대체본'},
        lambda c: {'kind': 'answer', 'goal_id': 'independent', 'evidence': [
            {'ref': c['selected_facts']['independent']['notice']}]},
    ])
    backend, saver = FixtureBackendClient(fixture_profile='robust'), MemorySaver()
    backend.todos = {
        'a': {'id': 'a', 'title': '과제 알파', 'type': 'PERSONAL_TODO'},
        'b': {'id': 'b', 'title': '과제 베타', 'type': 'PERSONAL_TODO'},
    }
    response = await invoke(planner, backend, saver)
    response = await invoke(planner, backend, saver, resume={
        'interruptId': response.metadata['interruptId'], 'approved': True,
    })
    assert response.metadata['pendingKind'] == 'selection'
    notice_ref = ref_of({'facts': response.metadata['facts']}, 'notice')
    response = await invoke(planner, backend, saver, resume={
        'interruptId': response.metadata['interruptId'], 'selection': 1,
    })
    choices = response.metadata['candidates']
    old_choice = next(c['choice'] for c in choices if c['title'] == '과제 알파')
    response = await invoke(planner, backend, saver, resume={
        'interruptId': response.metadata['interruptId'], 'selection': old_choice,
    })
    assert response.metadata['pendingAction']['args']['itemId'] == 'a'
    old_approval = response.metadata['interruptId']
    response = await invoke(planner, backend, saver, resume={
        'interruptId': old_approval, 'intentChange': '과제 알파 대신 과제 베타를 삭제해',
    })
    assert response.status == 'needs_input', response.answer
    assert response.metadata['missingFields'] == ['query']
    assert response.metadata['interruptId'] != old_approval
    context = planner.changed_context
    for name in ('selection', 'selected_facts', 'candidates', 'confirmed_selections', 'confirmed_fields'):
        assert 'g1' not in context[name]
    assert context['done'] == ['saved']
    assert context['selected_facts']['independent']['notice'] == notice_ref
    assert context['confirmed_selections']['independent']['notice'] == notice_ref
    assert set(context['failed_goals']) == {'dependent', 'transitive'}
    response = await invoke(planner, backend, saver, resume={
        'interruptId': response.metadata['interruptId'], 'fields': {'query': '베타'},
    })
    assert response.status == 'awaiting_approval', response.answer
    assert response.metadata['pendingAction']['args']['itemId'] == 'b'
    final = await invoke(planner, backend, saver, resume={
        'interruptId': response.metadata['interruptId'], 'approved': True,
    })
    assert final.metadata['executionStatus'] == 'partial', final.answer
    assert 'a' in backend.todos and 'b' not in backend.todos
    assert sum(todo['title'] == '기존 메모' for todo in backend.todos.values()) == 1
    assert all(todo['title'] != '실행하면 안 되는 대체본' for todo in backend.todos.values())
    assert any(event['type'] == 'goal_satisfied' and event['goalId'] == 'independent'
               for event in final.metadata['events'])


@pytest.mark.asyncio
@pytest.mark.parametrize('operation,kind,label', [
    ('delete', 'delete_todo', 'Todo 원본 삭제'),
    ('remove', 'remove_schedule', '일정 배치 해제 (Todo 유지)'),
])
async def test_approval_names_destructive_operation_before_dispatch(operation, kind, label):
    planner = ScriptedPlanner(operation, [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '운영체제'},
        {'kind': kind, 'goal_id': 'g1'},
    ])
    backend, saver = FixtureBackendClient(), MemorySaver()
    before = deepcopy(backend.todos)
    approval = await invoke(planner, backend, saver)
    if approval.metadata.get('pendingKind') == 'selection':
        approval = await invoke(planner, backend, saver, resume={
            'interruptId': approval.metadata['interruptId'], 'selection': 1,
        })
    assert approval.status == 'awaiting_approval', approval.answer
    assert label in approval.answer
    assert label in approval.pending_question
    assert backend.todos == before
    args = approval.metadata['pendingAction']['args']
    target = args['itemId' if operation == 'delete' else 'todoId']
    final = await invoke(planner, backend, saver, resume={
        'interruptId': approval.metadata['interruptId'], 'approved': True,
    })
    assert final.status == 'completed', final.answer
    if operation == 'delete':
        assert target not in backend.todos
    else:
        assert target in backend.todos
        assert backend.todos[target]['startsAt'] is None


@pytest.mark.parametrize(('action', 'before', 'expected'), [
    (
        {'operation': 'resize', 'args': {'duration': 90}},
        {'title': '팀 회의'},
        '팀 회의 일정 시간 변경: 90분',
    ),
    (
        {'operation': 'move', 'args': {'date': '2026-09-10'}},
        {'title': '팀 회의'},
        '팀 회의 일정 이동: 2026-09-10',
    ),
    (
        {'operation': 'update', 'args': {'title': '새 제목', 'completed': True}},
        {'title': '기존 제목', 'completed': False},
        '기존 제목 Todo 수정: 제목 기존 제목 → 새 제목, 완료 상태 미완료 → 완료',
    ),
])
def test_approval_line_names_the_exact_change(action, before, expected):
    from serinder_agent.graph_v3 import _approval_line

    assert _approval_line(action, before=before) == expected


@pytest.mark.asyncio
async def test_explicit_later_read_period_does_not_get_overwritten_by_clarification():
    planner = ScriptedPlanner('read', [
        {'kind': 'list_planner', 'goal_id': 'g1'},
        {'kind': 'list_planner', 'goal_id': 'g1', 'period': {'kind': 'week', 'weekOffset': 1}},
        lambda c: {'kind': 'answer', 'goal_id': 'g1', 'evidence': [{'ref': ref_of(c, 'planner', -1)}]},
    ])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    response = await invoke(planner, backend, saver, resume={
        'interruptId': first.metadata['interruptId'], 'fields': {'period': {'kind': 'week', 'weekOffset': 0}},
    })
    assert response.status == 'completed', response.answer
    reads = [r for r in response.data['results'] if r['tool'] == 'planner_query']
    assert [r['input']['from'][:10] for r in reads] == ['2026-09-07', '2026-09-14']
    assert planner.goal_calls == 1


@pytest.mark.asyncio
async def test_operation_only_intent_change_keeps_second_confirmed_todo():
    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            if '삭제' in question:
                self.kind = 'delete'
            return await super().goals(question, **kwargs)

        async def revise(self, question, **context):
            assert context['confirmed_target']['value']['id'] == 'b'
            return {'goals': [{'id': 'g1', 'kind': 'delete', 'description': question}],
                    'target_behavior': 'preserve'}

    backend, saver = FixtureBackendClient(), MemorySaver()
    backend.todos = {'a': {'id': 'a', 'title': '과제 알파', 'type': 'TODO'},
                     'b': {'id': 'b', 'title': '과제 베타', 'type': 'TODO'}}
    planner = Planner('move', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제'},
        {'kind': 'move_schedule', 'goal_id': 'g1', 'start': '2026-09-09T14:00:00+09:00', 'duration': 30},
        {'kind': 'delete_todo', 'goal_id': 'g1'},
    ])
    choice = await invoke(planner, backend, saver)
    second = next(c['choice'] for c in choice.metadata['candidates'] if c['title'] == '과제 베타')
    approval = await invoke(planner, backend, saver,
        resume={'interruptId': choice.metadata['interruptId'], 'selection': second})
    changed = await invoke(planner, backend, saver,
        resume={'interruptId': approval.metadata['interruptId'], 'intentChange': '이동 말고 삭제해'})
    assert changed.status == 'awaiting_approval', changed.answer
    assert changed.metadata['pendingAction']['args']['itemId'] == 'b'
    assert changed.metadata['interruptId'] != approval.metadata['interruptId']
    assert set(backend.todos) == {'a', 'b'}
    final = await invoke(planner, backend, saver,
        resume={'interruptId': changed.metadata['interruptId'], 'approved': True})
    assert final.status == 'completed', final.answer
    assert set(backend.todos) == {'a'}
