from copy import deepcopy
from datetime import datetime
import sys
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import MemorySaver

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from evaluate_fixture_e2e import FixtureBackendClient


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
async def test_verified_created_todo_is_bound_to_dependent_place_goal():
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

    place = await invoke(
        CreateThenPlacePlanner(), backend, saver, thread='v3-created-target',
        resume={'interruptId': create.metadata['interruptId'], 'approved': True},
    )

    assert place.status == 'awaiting_approval', place.answer
    assert place.metadata['pendingAction']['operation'] == 'place'
    assert place.metadata['pendingAction']['args']['todoId'] == 'todo-created-1'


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
