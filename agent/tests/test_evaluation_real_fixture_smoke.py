"""동일 60문항 계약을 실제 그래프/fixture로 통과시키는 결정적 smoke.

모델 제안만 고정하며 제품 그래프·HITL·쓰기·채점은 교체하지 않는다.
정확도 실험 결과가 아니라 평가 계층의 연결 증거다.
"""
import json
from pathlib import Path
import sys

import pytest
from langgraph.checkpoint.memory import MemorySaver

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
import evaluate_fixture_e2e as fixtures
import evaluate_graph_v3_e2e as runner
from serinder_agent.graph_v2 import run_agent_v2
from serinder_agent.graph_v3 import run_agent_v3
from serinder_agent.models import AgentIntent, IntentPlan
from serinder_agent.task_plan import LLMTaskPlanDecision
from serinder_agent.v3.models import GoalPlan, parse_action
from test_graph_v3_execution import ScriptedPlanner, ref_of


class MultiGoalPlanner:
    def __init__(self, goals, actions):
        self.plan = GoalPlan.model_validate({'goals': goals})
        self.actions = list(actions)

    async def goals(self, question, **kwargs):
        return self.plan

    async def next_action(self, context):
        action = self.actions.pop(0)
        return parse_action(action(context) if callable(action) else action)


def fact_ref(context, kind, *, tool=None, title=None):
    for ref, fact in context['facts'].items():
        if fact['kind'] != kind:
            continue
        value = fact['value']
        if tool is not None and value.get('tool') != tool:
            continue
        if title is not None and value.get('title') != title:
            continue
        return ref
    raise AssertionError(f'missing fact: kind={kind}, tool={tool}, title={title}')


@pytest.mark.asyncio
async def test_dc01_v2_frontend_approval_persists_notice_deadline_to_fixture():
    class Router:
        judge_model = None

        async def plan(self, question, **kwargs):
            return IntentPlan(
                intent=AgentIntent.TODO_CREATE,
                tool_candidates=['academic_search', 'academic_detail', 'todo_mutation'],
                operation='create',
                mutation_domain='todo',
                slots={'query': '폭력예방교육', 'title': '폭력예방교육 이수'},
                source='llm',
            )

        async def task_plan(self, request):
            return LLMTaskPlanDecision.model_validate({
                'goal': 'todo_create',
                'summary': '공지 마감일로 Todo 생성',
                'confidence': 0.9,
                'steps': [
                    {'id': 'search', 'tool': 'academic_search', 'operation': 'search',
                     'args': {'query': '폭력예방교육'}, 'outputKeys': ['notices', 'selectedNotice.id']},
                    {'id': 'detail', 'tool': 'academic_detail', 'operation': 'detail',
                     'dependsOn': ['search'], 'inputBindings': [{'targetArg': 'noticeId', 'sourceStepId': 'search', 'sourcePath': 'selectedNotice.id'}],
                     'outputKeys': ['notice', 'notice.content']},
                    {'id': 'create', 'tool': 'todo_mutation', 'operation': 'create',
                     'args': {'title': '폭력예방교육 이수'}, 'dependsOn': ['detail'],
                     'deferredArgs': ['dueDate'], 'requiresApproval': True,
                     'outputKeys': ['todo', 'todo.id']},
                ],
            })

        async def observe(self, request):
            if 'detail' in request.step_results:
                return {
                    'status': 'continue',
                    'facts': {'noticeDeadline': '2026-09-30'},
                    'stepPatches': [{'stepId': 'create', 'args': {'dueDate': '2026-09-30'}}],
                    'reason': '공지 본문에서 이수 기한 확인',
                }
            return {'status': 'continue', 'reason': '공지 상세 조회 필요'}

    backend = fixtures.FixtureBackendClient(fixture_profile='robust')
    saver = MemorySaver()
    pending = await run_agent_v2(
        '폭력예방교육 공지의 이수 기한을 확인하고 이번 주 Todo로 등록해줘',
        fixtures.FIXTURE_COOKIE,
        backend,
        router=Router(),
        checkpointer=saver,
        thread_id='dc01-v2-frontend-approval',
        now=fixtures.REFERENCE_NOW,
    )

    assert pending.status == 'awaiting_approval'
    assert 'todo-created-1' not in backend.todos

    completed = await run_agent_v2(
        '승인',
        fixtures.FIXTURE_COOKIE,
        backend,
        router=Router(),
        checkpointer=saver,
        thread_id='dc01-v2-frontend-approval',
        resume={'approved': True},
        now=fixtures.REFERENCE_NOW,
    )

    assert completed.status == 'completed'
    assert backend.todos['todo-created-1']['title'] == '폭력예방교육 이수'
    assert backend.todos['todo-created-1']['dueAt'] == '2026-09-30'
    assert [call['tool'] for call in backend.calls] == [
        'academic_search', 'academic_detail', 'todo_mutation',
    ]


@pytest.mark.asyncio
async def test_dc01_v3_completes_read_dependency_then_persists_notice_deadline():
    quote = '이수 기한은 2026년 9월 30일이며 eCampus 강의 수강 후 퀴즈를 완료하세요.'
    planner = MultiGoalPlanner([
        {'id': 'notice', 'kind': 'read', 'description': '폭력예방교육 공지 마감 확인'},
        {'id': 'create', 'kind': 'create', 'description': 'Todo 생성', 'depends_on': ['notice']},
    ], [
        {'kind': 'search_notices', 'goal_id': 'notice', 'query': '폭력예방교육'},
        lambda c: {'kind': 'extract_fact', 'goal_id': 'notice',
                   'source': {'ref': fact_ref(c, 'notice')}, 'value': '2026-09-30', 'quote': quote},
        lambda c: {'kind': 'answer', 'goal_id': 'notice', 'evidence': [
            {'ref': fact_ref(c, 'notice')}, {'ref': fact_ref(c, 'scalar')}]},
        lambda c: {'kind': 'create_todo', 'goal_id': 'create',
                   'title': {'ref': fact_ref(c, 'notice'), 'field': 'title'},
                   'due_date': {'ref': fact_ref(c, 'scalar'), 'field': 'value'}},
    ])
    backend = fixtures.FixtureBackendClient(fixture_profile='robust')
    saver = MemorySaver()
    pending = await run_agent_v3(
        '폭력예방교육 공지의 이수 기한을 확인하고 이번 주 Todo로 등록해줘',
        fixtures.FIXTURE_COOKIE, backend, planner=planner, checkpointer=saver,
        thread_id='dc01-v3', now=fixtures.REFERENCE_NOW,
    )

    assert pending.status == 'awaiting_approval'
    completed = await run_agent_v3(
        '승인', fixtures.FIXTURE_COOKIE, backend, planner=planner, checkpointer=saver,
        thread_id='dc01-v3', now=fixtures.REFERENCE_NOW,
        resume={'interruptId': pending.metadata['interruptId'], 'approved': True},
    )

    assert completed.status == 'completed', completed.answer
    created = backend.todos['todo-created-1']
    assert created['title'] == '[학부생 의무교육] 2026학년도 폭력예방교육 필수 이수 안내'
    assert created['dueAt'] == '2026-09-30'


@pytest.mark.asyncio
async def test_dc02_v3_uses_detail_read_result_deadline_and_places_created_todo():
    quote = '과제 제출 마감은 2026년 9월 9일 23시 59분이며 LMS에 업로드하세요.'
    title = '운영체제 과제 복습'
    planner = MultiGoalPlanner([
        {'id': 'read-notice', 'kind': 'read', 'description': '운영체제 공지 마감 확인'},
        {'id': 'create-review', 'kind': 'create', 'description': '복습 Todo 생성', 'depends_on': ['read-notice']},
        {'id': 'place-review', 'kind': 'place', 'description': '복습 Todo 배치', 'depends_on': ['create-review']},
    ], [
        {'kind': 'search_notices', 'goal_id': 'read-notice', 'query': '운영체제 과제'},
        lambda c: {'kind': 'read_notice', 'goal_id': 'read-notice',
                   'notice': {'ref': fact_ref(c, 'notice')}},
        lambda c: {'kind': 'extract_fact', 'goal_id': 'read-notice',
                   'source': {'ref': fact_ref(c, 'read_result', tool='academic_detail')[:-1]},
                   'value': '2026-09-09 23:59', 'quote': quote},
        lambda c: {'kind': 'answer', 'goal_id': 'read-notice', 'evidence': [
            {'ref': fact_ref(c, 'notice')}, {'ref': fact_ref(c, 'scalar')}]},
        lambda c: {'kind': 'create_todo', 'goal_id': 'create-review', 'title': title,
                   'due_date': {'ref': fact_ref(c, 'scalar'), 'field': 'value'}},
        lambda c: {'kind': 'place_schedule', 'goal_id': 'place-review',
                   'target': {'ref': fact_ref(c, 'todo', title=title)},
                   'start': '2026-09-09T14:00:00+09:00', 'duration': 60},
    ])
    backend = fixtures.FixtureBackendClient(fixture_profile='robust')
    saver = MemorySaver()
    first = await run_agent_v3(
        '운영체제 과제 공지 제출일을 읽고 마감 전 복습 Todo를 시간표에 배치해줘',
        fixtures.FIXTURE_COOKIE, backend, planner=planner, checkpointer=saver,
        thread_id='dc02-v3', now=fixtures.REFERENCE_NOW,
    )

    assert first.status == 'awaiting_approval'
    second = await run_agent_v3(
        '승인', fixtures.FIXTURE_COOKIE, backend, planner=planner, checkpointer=saver,
        thread_id='dc02-v3', now=fixtures.REFERENCE_NOW,
        resume={'interruptId': first.metadata['interruptId'], 'approved': True},
    )
    assert second.status == 'awaiting_approval'
    completed = await run_agent_v3(
        '승인', fixtures.FIXTURE_COOKIE, backend, planner=planner, checkpointer=saver,
        thread_id='dc02-v3', now=fixtures.REFERENCE_NOW,
        resume={'interruptId': second.metadata['interruptId'], 'approved': True},
    )

    assert completed.status == 'completed', completed.answer
    created = backend.todos['todo-created-1']
    assert created['title'] == title
    assert created['dueAt'] == '2026-09-09T23:59:00+09:00'
    assert created['startsAt'] == '2026-09-09T14:00:00+09:00'
    assert created['endsAt'] == '2026-09-09T15:00:00+09:00'


@pytest.mark.parametrize('case_id,kind,actions', [
    ('DC21', 'place', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '과제 복습'},
        lambda c: {'kind': 'select', 'goal_id': 'g1', 'candidates': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == 'todo'
            and fact['value'].get('inLibrary') and not fact['value'].get('completed')]},
        {'kind': 'place_schedule', 'goal_id': 'g1', 'start': '2026-09-09T14:00:00+09:00', 'duration': 60},
    ]),
    ('DC32', 'update', [
        {'kind': 'resolve_todo', 'goal_id': 'g1', 'query': '운영체제'},
        {'kind': 'update_todo', 'goal_id': 'g1', 'title': '운체 제출 준비'},
    ]),
    ('DC13', 'read', [
        {'kind': 'search_notices', 'goal_id': 'g1', 'query': '운영체제'},
        {'kind': 'list_planner', 'goal_id': 'g1', 'period': {'kind': 'week', 'weekOffset': 0}},
        lambda c: {'kind': 'analyze_schedule', 'goal_id': 'g1',
                   'period': {'kind': 'week', 'weekOffset': 0}, 'planner': {'ref': ref_of(c, 'planner')}},
        lambda c: {'kind': 'answer', 'goal_id': 'g1', 'evidence': [
            {'ref': ref} for ref, fact in c['facts'].items() if fact['kind'] == 'read_result']},
    ]),
])
async def test_real_v3_fixture_accepts_valid_observed_outcomes(case_id, kind, actions):
    contract = json.loads(runner.DEFAULT_MANIFEST.read_text())
    case = next(c for c in contract['cases'] if c['id'] == case_id)
    with runner.offline_network_guard():
        record = await runner._run_case(case, 'v3', contract,
            lambda observer: ScriptedPlanner(kind, actions), runner.RunConfig())
    assert record['response']['status'] == 'completed', record['response']
    assert record['score']['failures'] == [], record['score']
    assert all(x.startswith('manual_review:') for x in record['score']['unverifiable'])
    assert record['cost']['modelCalls'] == 0
    if case_id == 'DC21':
        assert record['score']['passed'] is True
        assert record['storedState']['todos']['todo-review']['startsAt'] == '2026-09-09T14:00:00+09:00'
    if case_id == 'DC32':
        assert record['storedState']['todos']['todo-os']['title'] == '운체 제출 준비'
        assert record['score']['verdict'] == 'unverifiable'  # semantic review still required
