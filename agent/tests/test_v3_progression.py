import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.v3.models import GoalPlan
from test_graph_v3_execution import ScriptedPlanner, FixtureBackendClient, invoke, ref_of


class GoalPlanner(ScriptedPlanner):
    def __init__(self, goals, actions):
        super().__init__('read', actions)
        self._goals = goals

    async def goals(self, question, **kwargs):
        self.goal_calls += 1
        return GoalPlan(goals=self._goals)


@pytest.mark.asyncio
async def test_verified_read_completion_advances_to_the_dependent_goal_without_answer_actions():
    planner = GoalPlanner([
        {'id': 'notices', 'kind': 'read', 'description': '공지 조회',
         'completion': {'evidence': 'notices'}},
        {'id': 'planner', 'kind': 'read', 'description': '이번 주 Todo 조회',
         'depends_on': ['notices'],
         'completion': {'evidence': 'planner', 'period': {'kind': 'week', 'weekOffset': 0}}},
    ], [
        {'kind': 'list_notices', 'goal_id': 'notices'},
        {'kind': 'list_planner', 'goal_id': 'planner',
         'period': {'kind': 'week', 'weekOffset': 0}},
    ])

    response = await invoke(planner, FixtureBackendClient(), MemorySaver(),
                            question='이번 주 공지와 Todo를 조회해줘')

    assert response.status == 'completed', response.answer
    satisfied = [event for event in response.metadata['events'] if event['type'] == 'goal_satisfied']
    assert [event['goalId'] for event in satisfied] == ['notices', 'planner']
    assert all(event['outcome'] == 'verified_read' for event in satisfied)


@pytest.mark.asyncio
async def test_wrong_period_read_does_not_satisfy_the_goal():
    planner = GoalPlanner([
        {'id': 'planner', 'kind': 'read', 'description': '이번 주 Todo 조회',
         'completion': {'evidence': 'planner', 'period': {'kind': 'week', 'weekOffset': 0}}},
    ], [
        {'kind': 'list_planner', 'goal_id': 'planner',
         'period': {'kind': 'week', 'weekOffset': 1}},
        {'kind': 'list_planner', 'goal_id': 'planner',
         'period': {'kind': 'week', 'weekOffset': 1}},
        {'kind': 'list_planner', 'goal_id': 'planner',
         'period': {'kind': 'week', 'weekOffset': 1}},
    ])

    response = await invoke(planner, FixtureBackendClient(), MemorySaver())

    assert response.status == 'error'
    assert not any(event['type'] == 'goal_satisfied' for event in response.metadata['events'])


@pytest.mark.asyncio
async def test_required_date_fact_delays_read_completion_until_grounded_extraction():
    backend = FixtureBackendClient()
    backend.notices = [{
        'id': 'notice-deadline', 'title': '과제 공지', 'content': '9월 30일까지 제출',
        'publishedAt': '2026-09-07T09:00:00+09:00', 'courseName': '운영체제',
    }]
    planner = GoalPlanner([
        {'id': 'notice', 'kind': 'read', 'description': '공지 마감일 확인',
         'completion': {'evidence': 'notices', 'required': ['date']}},
    ], [
        {'kind': 'list_notices', 'goal_id': 'notice'},
        lambda c: {'kind': 'extract_fact', 'goal_id': 'notice',
                   'source': {'ref': ref_of(c, 'notice')},
                   'value': '2026-09-30', 'quote': '9월 30일까지 제출'},
    ])

    response = await invoke(planner, backend, MemorySaver(), question='공지 마감일 알려줘')

    assert response.status == 'completed', response.answer
    accepted = next(event for event in response.metadata['events'] if event['type'] == 'fact_accepted')
    satisfied = next(event for event in response.metadata['events'] if event['type'] == 'goal_satisfied')
    assert accepted['seq'] < satisfied['seq']
    assert satisfied['outcome'] == 'verified_read'


@pytest.mark.asyncio
async def test_typed_read_cannot_be_completed_by_answer_without_required_evidence():
    planner = GoalPlanner([
        {'id': 'notice', 'kind': 'read', 'description': '공지 마감일 확인',
         'completion': {'evidence': 'notices', 'required': ['date']}},
    ], [
        {'kind': 'list_notices', 'goal_id': 'notice'},
        lambda c: {'kind': 'answer', 'goal_id': 'notice',
                   'evidence': [{'ref': ref_of(c, 'notice')}]},
        lambda c: {'kind': 'answer', 'goal_id': 'notice',
                   'evidence': [{'ref': ref_of(c, 'notice')}]},
        lambda c: {'kind': 'answer', 'goal_id': 'notice',
                   'evidence': [{'ref': ref_of(c, 'notice')}]},
    ])

    response = await invoke(planner, FixtureBackendClient(), MemorySaver())

    assert response.status == 'error'
    assert not any(event['type'] == 'goal_satisfied' for event in response.metadata['events'])


def test_invalidated_required_fact_cannot_satisfy_read_completion():
    from serinder_agent.v3.facts import FactStore, accept_fact
    from serinder_agent.v3.progression import verified_read_evidence

    store = FactStore('invalidated-read')
    source = 'notice-read-action'
    notice = store.add('notice', {
        'id': 'notice-deadline', 'title': '과제 공지', 'content': '2026-09-30까지 제출',
    }, source)
    read_result = store.add('read_result', {
        'tool': 'academic_search', 'candidates': [store.resolve(notice)],
    }, source)
    date_ref = accept_fact(store, notice, '2026-09-30', '2026-09-30까지 제출')
    run = {
        'now': '2026-09-07T09:00:00+09:00',
        'goals': [{
            'id': 'notice', 'kind': 'read', 'description': '공지 마감일 확인',
            'completion': {'evidence': 'notices', 'required': ['date']},
        }],
        'done': [],
        'facts': store.snapshot(),
        'invalidated_refs': [date_ref],
        'read_proofs': {read_result: {
            'goal_id': 'notice', 'tool': 'academic_search', 'input': {},
            'action_id': source, 'refs': [notice, read_result],
        }},
    }

    assert verified_read_evidence(run, 'notice') is None


def _notice_detail_run(*, search_notice_id='notice-svp', detail_notice_id='notice-svp'):
    from serinder_agent.v3.facts import FactStore, accept_fact

    store = FactStore('notice-detail-query')
    search_notice_value = {
        'id': search_notice_id,
        'title': '폭력예방교육 필수 이수 안내',
        'content': '이수 기한은 2026년 9월 30일입니다.',
    }
    search_action = 'notice-search-action'
    search_notice = store.add('notice', search_notice_value, search_action)
    search_result = store.add('read_result', {
        'tool': 'academic_search',
        'candidates': [search_notice_value],
        'selectedNotice': search_notice_value,
    }, search_action)
    detail_notice_value = {
        'id': detail_notice_id,
        'title': '폭력예방교육 필수 이수 안내',
        'content': '이수 기한은 2026년 9월 30일입니다.',
    }
    detail_action = 'notice-detail-action'
    detail_notice = store.add('notice', detail_notice_value, detail_action)
    detail_result = store.add('read_result', {
        'tool': 'academic_detail',
        'notice': detail_notice_value,
    }, detail_action)
    date_ref = accept_fact(
        store, detail_result, '2026-09-30', '이수 기한은 2026년 9월 30일입니다.',
    )
    run = {
        'now': '2026-09-07T09:00:00+09:00',
        'goals': [{
            'id': 'notice', 'kind': 'read', 'description': '폭력예방교육 공지 마감일 확인',
            'completion': {
                'evidence': 'notice_detail',
                'query': '폭력예방교육',
                'required': ['date'],
            },
        }],
        'done': [],
        'facts': store.snapshot(),
        'invalidated_refs': [],
        'read_proofs': {
            search_result: {
                'goal_id': 'notice', 'tool': 'academic_search',
                'input': {'query': '폭력예방교육'},
                'action_id': search_action,
                'refs': [search_notice, search_result],
            },
            detail_result: {
                'goal_id': 'notice', 'tool': 'academic_detail',
                'input': {'noticeId': detail_notice_id},
                'action_id': detail_action,
                'refs': [detail_notice, detail_result],
            },
        },
    }
    return run, detail_result, date_ref


def test_notice_detail_query_is_verified_by_same_goal_search_for_the_opened_notice():
    from serinder_agent.v3.progression import verified_read_evidence

    run, detail_result, date_ref = _notice_detail_run()

    assert verified_read_evidence(run, 'notice') == [detail_result, date_ref]


def test_notice_detail_query_rejects_a_notice_that_was_not_in_the_search_result():
    from serinder_agent.v3.progression import verified_read_evidence

    run, _, _ = _notice_detail_run(detail_notice_id='notice-other')

    assert verified_read_evidence(run, 'notice') is None


def test_read_completion_contract_is_rejected_on_non_read_goal():
    with pytest.raises(ValueError, match='read completion'):
        GoalPlan(goals=[{
            'id': 'create', 'kind': 'create', 'description': 'Todo 생성',
            'completion': {'evidence': 'todos', 'query': '과제'},
        }])
