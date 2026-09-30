from copy import deepcopy
from datetime import datetime
import sys
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import MemorySaver

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from v3_fixture import FixtureBackendClient


class ScriptedPlanner:
    def __init__(self, kind, actions):
        self.kind = kind
        self.actions = list(actions)
        self.goal_calls = 0

    async def goals(self, question, **kwargs):
        from serinder_agent.v3.models import GoalPlan
        self.goal_calls += 1
        return GoalPlan(goals=[{'id': 'g1', 'kind': self.kind, 'description': question}])

    async def next_action(self, context):
        from serinder_agent.v3.models import parse_action
        value = self.actions.pop(0)
        return parse_action(value(context) if callable(value) else value)

    async def revise(self, question, **context):
        plan = await self.goals(question, now=context['now'], history=context['history'])
        goals = [goal.model_dump() for goal in plan.goals]
        if len(goals) == 1:
            goals[0]['id'] = context['active_goal_id']
        return {'goals': goals, 'target_behavior': 'reselect'}


def ref_of(context, kind, index=0):
    return [key for key, value in context['facts'].items() if value['kind'] == kind][index]


async def invoke(planner, client, saver, *, resume=None, thread='v3-test', question='공지 알려줘', journal=None):
    from serinder_agent.graph_v3 import run_agent_v3
    return await run_agent_v3(question, 'fixture-session', client, planner=planner,
        checkpointer=saver, thread_id=thread, resume=resume, journal=journal,
        now=datetime.fromisoformat('2026-09-07T09:00:00+09:00'))


@pytest.mark.asyncio
async def test_read_returns_visible_notice_content():
    planner = ScriptedPlanner('read', [
        {'kind': 'list_notices', 'goal_id': 'g1'},
        lambda c: {'kind': 'answer', 'goal_id': 'g1', 'evidence': [{'ref': ref_of(c, 'notice')}]},
    ])
    response = await invoke(planner, FixtureBackendClient(), MemorySaver())
    assert response.status == 'completed'
    assert '폭력예방' in response.answer
    assert response.metadata['graphVersion'] == 'v3'


@pytest.mark.asyncio
async def test_missing_title_resumes_without_regenerating_goals_then_approves():
    planner = ScriptedPlanner('create', [{'kind': 'create_todo', 'goal_id': 'g1'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    before = deepcopy(backend.todos)
    question = '할 일을 만들어줘'
    response = await invoke(planner, backend, saver, question=question)
    assert response.status == 'needs_input'
    assert 'title' in response.metadata['missingFields']
    response = await invoke(planner, backend, saver, resume={'interruptId': response.metadata['interruptId'], 'fields': {'title': '검증 과제'}})
    assert response.status == 'awaiting_approval'
    assert backend.todos == before
    token = response.metadata['interruptId']
    response = await invoke(planner, backend, saver, resume={'interruptId': token, 'approved': True})
    assert response.status == 'completed'
    assert sum(t['title'] == '검증 과제' for t in backend.todos.values()) == 1
    assert planner.goal_calls == 1
    duplicate = await invoke(planner, backend, saver, resume={'interruptId': token, 'approved': True})
    assert duplicate.status == 'error'
    assert sum(t['title'] == '검증 과제' for t in backend.todos.values()) == 1


@pytest.mark.asyncio
async def test_missing_schedule_title_cannot_be_invented_by_the_model():
    class Planner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[{
                'id': 'create', 'kind': 'create', 'description': '새 일정 생성',
                'schedule': {'target_intent': 'new', 'title': None},
            }])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            return parse_action({
                'kind': 'create_todo', 'goal_id': 'create', 'title': '모델이 지어낸 제목',
            })

    backend = FixtureBackendClient()
    response = await invoke(Planner(), backend, MemorySaver(), thread='missing-schedule-title')

    assert response.status == 'needs_input'
    assert response.metadata['missingFields'] == ['title']
    assert '모델이 지어낸 제목' not in response.answer
    assert not any(call['tool'] == 'todo_mutation' for call in backend.calls)


@pytest.mark.asyncio
async def test_missing_existing_schedule_query_cannot_be_invented_by_the_model():
    class Planner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[{
                'id': 'place', 'kind': 'place', 'description': '기존 일정 배치',
                'schedule': {'target_intent': 'existing', 'query': None,
                             'start': '2026-09-20T12:00:00+09:00', 'duration': 60},
            }])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            return parse_action({
                'kind': 'resolve_todo', 'goal_id': 'place', 'query': '모델이 지어낸 검색어',
            })

    backend = FixtureBackendClient()
    response = await invoke(Planner(), backend, MemorySaver(), thread='missing-schedule-query')

    assert response.status == 'needs_input'
    assert response.metadata['missingFields'] == ['query']
    assert not any(call['tool'] == 'todo_resolve' for call in backend.calls)


@pytest.mark.asyncio
async def test_existing_move_duration_is_derived_from_verified_todo_not_model_guess():
    class Planner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[{
                'id': 'move', 'kind': 'move', 'description': '기존 일정 이동',
                'schedule': {
                    'target_intent': 'existing', 'query': '검증 일정',
                    'start': '2026-09-20T14:00:00+09:00',
                    'duration': None, 'duration_source': 'existing',
                },
            }])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if not context['facts']:
                return parse_action({
                    'kind': 'resolve_todo', 'goal_id': 'move', 'query': '모델 검색어',
                })
            return parse_action({
                'kind': 'move_schedule', 'goal_id': 'move', 'duration': 30,
                'start': '2026-09-20T09:00:00+09:00',
            })

    backend = FixtureBackendClient()
    backend.todos = {'verified': {
        'id': 'verified', 'type': 'PERSONAL_TODO', 'title': '검증 일정',
        'startsAt': '2026-09-19T10:00:00+09:00',
        'endsAt': '2026-09-19T11:00:00+09:00',
        'scheduledDate': '2026-09-19', 'allDay': False, 'completed': False,
    }}
    response = await invoke(Planner(), backend, MemorySaver(), thread='existing-duration')

    assert response.status == 'awaiting_approval', response.answer
    assert response.metadata['pendingAction']['args']['start'] == '2026-09-20T14:00:00+09:00'
    assert response.metadata['pendingAction']['args']['duration'] == 60


@pytest.mark.asyncio
async def test_create_and_dependent_place_share_one_bound_approval():
    class CreateThenPlacePlanner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[
                {'id': 'create', 'kind': 'create', 'description': '복습 Todo 생성'},
                {'id': 'place', 'kind': 'place', 'description': '생성한 Todo 배치', 'depends_on': ['create']},
            ])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if 'create' not in context['done']:
                return parse_action({'kind': 'create_todo', 'goal_id': 'create', 'title': '운영체제 과제 복습'})
            return parse_action({
                'kind': 'place_schedule', 'goal_id': 'place',
                'start': '2026-09-09T14:00:00+09:00', 'duration': 60,
            })

    backend, saver = FixtureBackendClient(), MemorySaver()
    create = await invoke(CreateThenPlacePlanner(), backend, saver, thread='v3-created-target')
    assert create.status == 'awaiting_approval'
    assert len(create.metadata['actions']) == 2
    assert create.metadata['actions'][1]['targetFromGoal'] == 'create'
    assert 'f071ca8d' not in create.answer
    assert 'PERSONAL_TODO' not in create.answer

    completed = await invoke(
        CreateThenPlacePlanner(), backend, saver, thread='v3-created-target',
        resume={'interruptId': create.metadata['interruptId'], 'approved': True},
    )

    assert completed.status == 'completed', completed.answer
    assert sum(event['type'] == 'awaiting_approval' for event in completed.metadata['events']) == 1
    assert backend.todos['todo-created-1']['startsAt'] == '2026-09-09T14:00:00+09:00'
    assert 'ID:' not in completed.answer
    assert 'PERSONAL_TODO' not in completed.answer


@pytest.mark.asyncio
@pytest.mark.parametrize(('schedule_patch', 'field', 'replacement'), [
    ({'duration': 72}, 'duration', '60분'),
    ({'start': {'kind': 'relative_day', 'dayOffset': 1, 'time': '12:10'}},
     'start', '2026-09-08T12:30:00+09:00'),
    ({'start': {'kind': 'relative_day', 'dayOffset': 1}},
     'start', '2026-09-08T12:30:00+09:00'),
    ({'start': None}, 'start', '2026-09-08T12:30:00+09:00'),
])
async def test_invalid_dependent_schedule_is_corrected_before_create_write(
        schedule_patch, field, replacement):
    class Planner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            schedule = {
                'target_intent': 'new', 'title': '격자 검증 미팅',
                'start': '2026-09-08T12:00:00+09:00', 'duration': 60,
            }
            schedule.update(schedule_patch)
            return GoalPlan(goals=[
                {'id': 'create', 'kind': 'create', 'description': '미팅 생성',
                 'schedule': schedule},
                {'id': 'place', 'kind': 'place', 'description': '미팅 배치',
                 'depends_on': ['create'], 'schedule': schedule},
            ])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if 'create' not in context['done']:
                return parse_action({'kind': 'create_todo', 'goal_id': 'create'})
            return parse_action({'kind': 'place_schedule', 'goal_id': 'place'})

    backend, saver = FixtureBackendClient(), MemorySaver()
    waiting = await invoke(
        Planner(), backend, saver, thread=f'invalid-dependent-{field}',
        question='격자 검증 미팅 일정 추가',
    )

    assert waiting.status == 'needs_input', waiting.answer
    assert waiting.metadata['missingFields'] == [field]
    assert not any(call['tool'] in {'todo_mutation', 'schedule_mutation'} for call in backend.calls)

    approval = await invoke(Planner(), backend, saver, thread=f'invalid-dependent-{field}', resume={
        'interruptId': waiting.metadata['interruptId'], 'fields': {field: replacement},
    })
    assert approval.status == 'awaiting_approval', approval.answer
    assert len(approval.metadata['actions']) == 2
    assert not any(call['tool'] in {'todo_mutation', 'schedule_mutation'} for call in backend.calls)

    completed = await invoke(Planner(), backend, saver, thread=f'invalid-dependent-{field}', resume={
        'interruptId': approval.metadata['interruptId'], 'approved': True,
    })
    assert completed.status == 'completed', completed.answer
    created = next(todo for todo in backend.todos.values() if todo['title'] == '격자 검증 미팅')
    assert created['startsAt'].endswith(('12:00:00+09:00', '12:30:00+09:00'))


@pytest.mark.asyncio
async def test_schedule_request_context_supplies_new_meeting_values_and_default_duration():
    class Planner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            schedule = {
                'target_intent': 'new', 'title': '삼성전자 미팅',
                'start': {'kind': 'relative_day', 'dayOffset': 1, 'time': '12:00'},
                'duration': 60, 'duration_source': 'default',
            }
            return GoalPlan(goals=[
                {'id': 'create', 'kind': 'create', 'description': '새 미팅 Todo 생성',
                 'schedule': schedule},
                {'id': 'place', 'kind': 'place', 'description': '생성한 미팅 일정 배치',
                 'depends_on': ['create'], 'schedule': schedule},
            ])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if 'create' not in context['done']:
                return parse_action({'kind': 'create_todo', 'goal_id': 'create'})
            return parse_action({'kind': 'place_schedule', 'goal_id': 'place'})

    backend, saver = FixtureBackendClient(), MemorySaver()
    approval = await invoke(
        Planner(), backend, saver, thread='meeting-request-context',
        question='내일 오후 12시에 삼성전자 미팅있어. 일정 잡아저ㅜ',
    )

    assert approval.status == 'awaiting_approval', approval.answer
    assert approval.metadata['missingFields'] == []
    assert len(approval.metadata['actions']) == 2
    assert approval.metadata['actions'][0]['args']['title'] == '삼성전자 미팅'
    assert approval.metadata['actions'][1]['args']['start'] == '2026-09-08T12:00:00+09:00'
    assert approval.metadata['actions'][1]['args']['duration'] == 60
    assert '검색어' not in approval.answer
    assert '기본 1시간' in approval.answer


@pytest.mark.asyncio
async def test_schedule_request_context_overrides_conflicting_model_action_values():
    class Planner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            schedule = {
                'target_intent': 'new', 'title': '삼성전자 미팅',
                'start': '2026-09-20T12:00:00+09:00',
                'duration': 60, 'duration_source': 'default',
            }
            return GoalPlan(goals=[
                {'id': 'create', 'kind': 'create', 'description': '미팅 생성',
                 'schedule': schedule},
                {'id': 'place', 'kind': 'place', 'description': '미팅 배치',
                 'depends_on': ['create'], 'schedule': schedule},
            ])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if 'create' not in context['done']:
                return parse_action({
                    'kind': 'create_todo', 'goal_id': 'create', 'title': '모델이 바꾼 제목',
                })
            return parse_action({
                'kind': 'place_schedule', 'goal_id': 'place',
                'start': '2026-09-20T13:00:00+09:00', 'duration': 90,
            })

    backend, saver = FixtureBackendClient(), MemorySaver()
    approval = await invoke(Planner(), backend, saver, thread='schedule-context-conflict')

    assert approval.status == 'awaiting_approval', approval.answer
    assert '삼성전자 미팅 Todo 생성' in approval.answer
    assert '2026-09-20 12:00–13:00 (기본 1시간)' in approval.answer
    assert '모델이 바꾼 제목' not in approval.answer
    assert '13:00–14:30' not in approval.answer
    completed = await invoke(Planner(), backend, saver, thread='schedule-context-conflict', resume={
        'interruptId': approval.metadata['interruptId'], 'approved': True,
    })
    assert completed.status == 'completed', completed.answer
    created = [item for item in backend.todos.values() if item.get('title') == '삼성전자 미팅']
    assert len(created) == 1
    assert created[0]['startsAt'] == '2026-09-20T12:00:00+09:00'
    assert created[0]['endsAt'] == '2026-09-20T13:00:00+09:00'


@pytest.mark.asyncio
async def test_existing_schedule_context_supplies_the_resolve_query():
    class Planner:
        def __init__(self):
            self.calls = 0

        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[{
                'id': 'place', 'kind': 'place', 'description': '기존 미팅 배치',
                'schedule': {
                    'target_intent': 'existing', 'query': '삼성전자 미팅',
                    'start': {'kind': 'relative_day', 'dayOffset': 1, 'time': '12:00'},
                    'duration': 60, 'duration_source': 'user',
                },
            }])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            self.calls += 1
            if self.calls == 1:
                return parse_action({'kind': 'resolve_todo', 'goal_id': 'place'})
            return parse_action({'kind': 'place_schedule', 'goal_id': 'place'})

    backend, saver = FixtureBackendClient(), MemorySaver()
    backend.todos = {
        'existing': {'id': 'existing', 'title': '삼성전자 미팅', 'type': 'PERSONAL_TODO'},
    }
    approval = await invoke(
        Planner(), backend, saver, thread='existing-meeting-context',
        question='기존 삼성전자 미팅을 내일 12시로 배치해줘',
    )

    assert approval.status == 'awaiting_approval', approval.answer
    assert approval.metadata['pendingAction']['args']['todoId'] == 'existing'
    assert approval.metadata['pendingAction']['args']['start'] == '2026-09-08T12:00:00+09:00'
    assert not any(event['type'] == 'needs_input' for event in approval.metadata['events'])


@pytest.mark.asyncio
@pytest.mark.parametrize(('goal_kind', 'schedule', 'action', 'missing'), [
    ('create', {'target_intent': 'new'}, {'kind': 'create_todo', 'goal_id': 'g1'}, 'title'),
    ('place', {'target_intent': 'existing'}, {'kind': 'resolve_todo', 'goal_id': 'g1'}, 'query'),
])
async def test_schedule_context_with_a_genuinely_missing_slot_asks_for_it(
        goal_kind, schedule, action, missing):
    class Planner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[{
                'id': 'g1', 'kind': goal_kind, 'description': '일정 요청', 'schedule': schedule,
            }])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            return parse_action(action)

    response = await invoke(Planner(), FixtureBackendClient(), MemorySaver(),
                            thread=f'missing-schedule-{missing}')

    assert response.status == 'needs_input', response.answer
    assert response.metadata['missingFields'] == [missing]


@pytest.mark.asyncio
async def test_batch_preview_cannot_change_the_dependent_goal_operation():
    class Planner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[
                {'id': 'create', 'kind': 'create', 'description': 'Todo 생성'},
                {'id': 'place', 'kind': 'place', 'description': '일정 배치', 'depends_on': ['create']},
            ])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if 'create' not in context['done']:
                return parse_action({'kind': 'create_todo', 'goal_id': 'create', 'title': '보존할 Todo'})
            return parse_action({'kind': 'delete_todo', 'goal_id': 'place'})

    backend, saver = FixtureBackendClient(), MemorySaver()
    approval = await invoke(Planner(), backend, saver, thread='v3-batch-operation-guard')

    assert approval.status == 'awaiting_approval'
    assert len(approval.metadata['actions']) == 1
    assert approval.metadata['actions'][0]['operation'] == 'create'
    assert not any(call['tool'] in {'todo_mutation', 'schedule_mutation'} for call in backend.calls)


@pytest.mark.asyncio
async def test_dependent_batch_preview_rebinds_an_invalid_target_to_the_created_todo():
    class Planner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[
                {'id': 'create', 'kind': 'create', 'description': 'Todo 생성'},
                {'id': 'place', 'kind': 'place', 'description': '일정 배치', 'depends_on': ['create']},
            ])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if 'create' not in context['done']:
                return parse_action({'kind': 'create_todo', 'goal_id': 'create', 'title': '보존할 Todo'})
            return parse_action({
                'kind': 'place_schedule', 'goal_id': 'place', 'target': {'ref': 'bogus'},
                'start': '2026-09-09T14:00:00+09:00', 'duration': 60,
            })

    backend, saver = FixtureBackendClient(), MemorySaver()
    approval = await invoke(Planner(), backend, saver, thread='v3-invalid-batch-target')

    assert approval.status == 'awaiting_approval'
    assert len(approval.metadata['actions']) == 2
    assert approval.metadata['actions'][0]['operation'] == 'create'
    assert approval.metadata['actions'][1]['operation'] == 'place'
    assert backend.todos.get('todo-created-1') is None

    completed = await invoke(
        Planner(), backend, saver, thread='v3-invalid-batch-target',
        resume={'interruptId': approval.metadata['interruptId'], 'approved': True},
    )

    assert completed.status == 'completed'
    assert backend.todos['todo-created-1']['startsAt'] == '2026-09-09T14:00:00+09:00'


@pytest.mark.asyncio
async def test_stale_resume_and_expired_checkpoint_never_write():
    planner = ScriptedPlanner('create', [{'kind': 'create_todo', 'goal_id': 'g1', 'title': '금지'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    first = await invoke(planner, backend, saver)
    assert first.status == 'awaiting_approval'
    before = deepcopy(backend.todos)
    response = await invoke(planner, backend, saver, resume={'interruptId': 'wrong', 'approved': True})
    assert response.status == 'awaiting_approval'
    assert response.metadata['inputRejected'] is True
    assert response.metadata['interruptId'] == first.metadata['interruptId']
    expired = await invoke(planner, backend, MemorySaver(), resume={'interruptId': first.metadata['interruptId'], 'approved': True})
    assert expired.status == 'error'
    assert backend.todos == before


@pytest.mark.asyncio
async def test_rejection_cancels_without_write():
    planner = ScriptedPlanner('create', [{'kind': 'create_todo', 'goal_id': 'g1', 'title': '금지'}])
    backend, saver = FixtureBackendClient(), MemorySaver()
    before = deepcopy(backend.todos)
    first = await invoke(planner, backend, saver)
    response = await invoke(planner, backend, saver, resume={'interruptId': first.metadata['interruptId'], 'approved': False})
    assert response.status == 'cancelled'
    assert backend.todos == before


@pytest.mark.asyncio
async def test_invalid_proposal_preserves_read_results_and_can_repair():
    planner = ScriptedPlanner('read', [
        {'kind': 'list_notices', 'goal_id': 'g1'},
        {'kind': 'list_notices', 'goal_id': 'g1', 'args': {'notice': 'bad'}},
        lambda c: {'kind': 'answer', 'goal_id': 'g1', 'evidence': [{'ref': ref_of(c, 'notice')}]},
    ])
    response = await invoke(planner, FixtureBackendClient(), MemorySaver())
    assert response.status == 'completed'
    assert any(e['type'] == 'proposal_rejected' for e in response.metadata['events'])


@pytest.mark.asyncio
async def test_blocked_dependent_goal_feedback_guides_read_goal_completion():
    class DependencyPlanner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[
                {'id': 'read', 'kind': 'read', 'description': '공지 확인'},
                {'id': 'create', 'kind': 'create', 'description': 'Todo 생성', 'depends_on': ['read']},
            ])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if not context['facts']:
                return parse_action({'kind': 'list_notices', 'goal_id': 'read'})
            if context.get('feedback'):
                feedback = context['feedback']
                if 'read' not in feedback or 'answer' not in feedback:
                    raise RuntimeError('dependency feedback did not name the blocked goal and completion action')
                notice = ref_of(context, 'notice')
                return parse_action({'kind': 'answer', 'goal_id': 'read', 'evidence': [{'ref': notice}]})
            if 'read' not in context['done']:
                return parse_action({'kind': 'create_todo', 'goal_id': 'create', 'title': '후속 Todo'})
            return parse_action({'kind': 'create_todo', 'goal_id': 'create', 'title': '후속 Todo'})

    planner = DependencyPlanner()
    backend, saver = FixtureBackendClient(), MemorySaver()
    pending = await invoke(planner, backend, saver, thread='v3-dependency-repair')

    assert pending.status == 'awaiting_approval', pending.answer
    assert not any(item['title'] == '후속 Todo' for item in backend.todos.values())
    rejection = next(event for event in pending.metadata['events'] if event['type'] == 'proposal_rejected')
    assert 'read' in rejection['reason']
    assert 'answer' in rejection['reason']

    completed = await invoke(
        planner,
        backend,
        saver,
        thread='v3-dependency-repair',
        resume={'interruptId': pending.metadata['interruptId'], 'approved': True},
    )

    assert completed.status == 'completed'
    assert sum(item['title'] == '후속 Todo' for item in backend.todos.values()) == 1


@pytest.mark.asyncio
async def test_completed_goal_feedback_names_the_ready_unsatisfied_goal():
    class RepeatingPlanner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[
                {'id': 'read', 'kind': 'read', 'description': '공지 확인'},
                {'id': 'create', 'kind': 'create', 'description': 'Todo 생성', 'depends_on': ['read']},
            ])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if not context['facts']:
                return parse_action({'kind': 'list_notices', 'goal_id': 'read'})
            if 'read' not in context['done']:
                return parse_action({
                    'kind': 'answer', 'goal_id': 'read',
                    'evidence': [{'ref': ref_of(context, 'notice')}],
                })
            if context.get('feedback'):
                assert 'read' in context['feedback']
                assert 'create' in context['feedback']
                return parse_action({'kind': 'create_todo', 'goal_id': 'create', 'title': '후속 Todo'})
            return parse_action({
                'kind': 'answer', 'goal_id': 'read',
                'evidence': [{'ref': ref_of(context, 'notice')}],
            })

    backend = FixtureBackendClient()
    pending = await invoke(
        RepeatingPlanner(), backend, MemorySaver(), thread='v3-completed-goal-repair',
    )

    assert pending.status == 'awaiting_approval'
    rejection = next(event for event in pending.metadata['events'] if event['type'] == 'proposal_rejected')
    assert 'read' in rejection['reason']
    assert 'create' in rejection['reason']


@pytest.mark.asyncio
async def test_repeated_fact_extraction_guides_read_goal_to_answer():
    class RepeatingExtractionPlanner:
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[
                {'id': 'read', 'kind': 'read', 'description': '공지 확인'},
                {'id': 'extract', 'kind': 'read', 'description': '마감 추출', 'depends_on': ['read']},
                {'id': 'create', 'kind': 'create', 'description': 'Todo 생성', 'depends_on': ['extract']},
            ])

        async def next_action(self, context):
            from serinder_agent.v3.models import parse_action
            if not context['facts']:
                return parse_action({'kind': 'list_notices', 'goal_id': 'read'})
            notice = ref_of(context, 'notice')
            if 'read' not in context['done']:
                return parse_action({'kind': 'answer', 'goal_id': 'read', 'evidence': [{'ref': notice}]})
            scalars = [ref for ref, fact in context['facts'].items() if fact['kind'] == 'scalar']
            if 'extract' not in context['done']:
                if context.get('feedback'):
                    assert 'answer' in context['feedback']
                    assert scalars[0] in context['feedback']
                    return parse_action({
                        'kind': 'answer', 'goal_id': 'extract',
                        'evidence': [{'ref': notice}, {'ref': scalars[0]}],
                    })
                return parse_action({
                    'kind': 'extract_fact', 'goal_id': 'extract', 'source': {'ref': notice},
                    'value': '2026-09-30',
                    'quote': '이수 기한은 2026년 9월 30일이며 eCampus 강의 수강 후 퀴즈를 완료하세요.',
                })
            return parse_action({'kind': 'create_todo', 'goal_id': 'create', 'title': '후속 Todo'})

    pending = await invoke(
        RepeatingExtractionPlanner(), FixtureBackendClient(), MemorySaver(),
        thread='v3-repeated-extraction-repair',
    )

    assert pending.status == 'awaiting_approval', pending.answer
    rejection = next(event for event in pending.metadata['events'] if event['type'] == 'proposal_rejected')
    assert 'answer' in rejection['reason']
