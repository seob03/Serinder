"""Goal outcomes must follow scoped tool evidence, never a model success claim."""
from copy import deepcopy

import pytest

from serinder_agent.v3.executor import ingest_result
from serinder_agent.v3.facts import FactStore, accept_fact
from serinder_agent.v3.models import Goal, parse_action


def outcomes():
    from serinder_agent.v3 import goal_outcomes
    return goal_outcomes


def run_state(kind='update', conditional=True):
    goal = {'id': 'g', 'kind': kind, 'description': '기존 과제가 있으면 수정'}
    if conditional:
        goal['condition'] = {'kind': 'target_exists', 'query': '과제'}
    return {'id': 'r', 'goals': [goal], 'facts': {}, 'results': [], 'invalidated_refs': []}


def read(run, action, tool, output):
    store = FactStore(run['id'], run['facts'])
    refs = ingest_result(store, tool, output, 'read-' + str(len(run['results'])))
    run['facts'] = store.snapshot()
    run['results'].append({'goalId': action['goal_id'], 'tool': tool, 'output': output, 'refs': refs,
                          'input': {'query': action['query']} if 'query' in action else {},
                          'actionId': 'read-' + str(len(run['results']))})
    outcomes().record_read_proof(run, parse_action(action), refs)
    return {kind: [ref for ref in refs if run['facts'][ref]['kind'] == kind]
            for kind in {run['facts'][ref]['kind'] for ref in refs}}


def lookup(run, items=None, query='과제', goal='g'):
    return read(run, {'kind': 'resolve_todo', 'goal_id': goal, 'query': query},
                'todo_resolve', {'candidates': items or []})


def noop(ref):
    return parse_action({'kind': 'no_change', 'goal_id': 'g', 'evidence': {'ref': ref}})


def test_conditional_goal_and_no_change_are_typed_without_success_claims():
    goal = Goal.model_validate(run_state()['goals'][0])
    assert goal.condition.query == '과제'
    action = noop('registered-result')
    assert action.evidence.ref == 'registered-result'
    with pytest.raises(ValueError):
        goal.condition.query = '다른 과제'
    with pytest.raises(ValueError):
        goal.condition = None
    for extra in ({'approved': True}, {'condition_false': True}, {'target_id': 'raw-id'}):
        with pytest.raises(ValueError):
            parse_action({'kind': 'no_change', 'goal_id': 'g', 'evidence': {'ref': 'r'}, **extra})


@pytest.mark.parametrize('condition', [
    {'kind': 'target_exists', 'query': '  '}, {'kind': 'anything', 'query': '과제'},
    {'kind': 'target_exists', 'query': '과제', 'target_id': 'raw-id'},
])
def test_goal_rejects_unverifiable_conditions(condition):
    with pytest.raises(ValueError):
        Goal.model_validate({**run_state()['goals'][0], 'condition': condition})


def test_empty_successful_lookup_completes_without_mutating_state():
    run = run_state()
    refs = lookup(run)
    before = deepcopy(run)
    summary = outcomes().no_change_summary(run, noop(refs['read_result'][0]))
    assert '과제' in summary and '없어' in summary and '변경하지 않았' in summary
    assert run == before


@pytest.mark.parametrize('failure', ['present', 'unconditional', 'query', 'owner_goal', 'invalidated',
                                     'raw_id', 'unrecorded', 'error', 'old_empty'])
def test_no_change_cannot_bypass_condition_or_evidence(failure):
    run = run_state(conditional=failure != 'unconditional')
    if failure == 'owner_goal':
        run['goals'].append({'id': 'other', 'kind': 'read', 'description': '다른 조회'})
    refs = lookup(run, [{'id': 't', 'title': '과제'}] if failure == 'present' else [],
                  query='다른 조회' if failure == 'query' else '과제',
                  goal='other' if failure == 'owner_goal' else 'g')
    ref = refs['read_result'][0]
    if failure == 'invalidated':
        run['invalidated_refs'] = [ref]
    elif failure == 'raw_id':
        ref = 'todo-raw-id'
    elif failure == 'unrecorded':
        run['read_proofs'] = {}
    elif failure == 'error':
        run['results'][0]['output']['error'] = 'lookup failed'
    elif failure == 'old_empty':
        lookup(run, [{'id': 'new', 'title': '과제'}])
    with pytest.raises(ValueError):
        outcomes().no_change_summary(run, noop(ref))


def test_real_write_requires_nonempty_same_query_proof_and_its_target():
    run = run_state()
    refs = lookup(run, [{'id': 't', 'title': '과제'}])
    action = parse_action({'kind': 'update_todo', 'goal_id': 'g', 'target': {'ref': refs['todo'][0]}, 'title': '수정'})
    assert outcomes().validate_mutation_condition(run, action) is None
    run['goals'][0]['condition']['query'] = '다른 과제'
    with pytest.raises(ValueError):
        outcomes().validate_mutation_condition(run, action)
    run['goals'][0]['condition']['query'] = '과제'
    lookup(run)
    with pytest.raises(ValueError):
        outcomes().validate_mutation_condition(run, action)


def test_conditional_write_accepts_exact_query_lookup_from_dependency_goal():
    run = run_state()
    run['goals'].insert(0, {
        'id': 'lookup', 'kind': 'read', 'description': '기존 과제 조회',
        'completion': {'evidence': 'todos', 'query': '과제'},
    })
    run['goals'][1]['depends_on'] = ['lookup']
    refs = lookup(run, [{'id': 't', 'title': '과제'}], goal='lookup')
    action = parse_action({
        'kind': 'update_todo', 'goal_id': 'g',
        'target': {'ref': refs['todo'][0], 'field': 'id'}, 'title': '수정',
    })

    assert outcomes().validate_mutation_condition(run, action) is None


def test_conditional_write_rejects_target_from_another_lookup():
    run = run_state()
    other = lookup(run, [{'id': 'other', 'title': '다른 과제'}], query='다른 과제')['todo'][0]
    lookup(run, [{'id': 't', 'title': '과제'}])
    with pytest.raises(ValueError):
        outcomes().validate_mutation_condition(run, parse_action({
            'kind': 'delete_todo', 'goal_id': 'g', 'target': {'ref': other}}))


def coverage_fixture():
    run = run_state('compare', False)
    notices = read(run, {'kind': 'list_notices', 'goal_id': 'g'}, 'academic_list',
                   {'candidates': [{'id': 'n1', 'title': '장학금 신청'}, {'id': 'n2', 'title': '과제 제출'}]})
    todos = read(run, {'kind': 'summarize_deadlines', 'goal_id': 'g'}, 'deadline_summary',
                 {'deadlines': [{'id': 't1', 'title': '과제 제출', 'dueAt': '2026-09-09'}]})
    comparison = {'kind': 'missing_todos', 'notices': {'ref': notices['read_result'][0]},
                  'todos': {'ref': todos['read_result'][0]},
                  'matches': [{'notice': {'ref': notices['notice'][1]}, 'todo': {'ref': todos['todo'][0]}}],
                  'unmatched': [{'ref': notices['notice'][0]}]}
    return run, comparison


def answer(comparison):
    refs = [comparison[k] for k in ('notices', 'todos')] if comparison['kind'] == 'missing_todos' else [comparison['left'], comparison['right']]
    return parse_action({'kind': 'answer', 'goal_id': 'g', 'evidence': refs, 'comparison': comparison})


def test_comparison_identifies_missing_task_not_just_source_lists():
    run, comparison = coverage_fixture()
    summary = outcomes().comparison_summary(run, answer(comparison))
    assert '장학금 신청' in summary and '누락' in summary
    assert '의미 대응 제안' in summary
    comparison['matches'].append({'notice': comparison['unmatched'].pop(), 'todo': comparison['matches'][0]['todo']})
    assert '누락된 Todo가 없습니다' in outcomes().comparison_summary(run, answer(comparison))


@pytest.mark.parametrize('failure', ['unclassified', 'duplicate', 'wrong_type', 'unrelated', 'invalidated', 'no_comparison', 'no_evidence'])
def test_comparison_rejects_missing_coverage_wrong_sources_and_bare_lists(failure):
    run, comparison = coverage_fixture()
    if failure == 'unclassified':
        comparison['unmatched'] = []
    elif failure == 'duplicate':
        comparison['unmatched'].append(comparison['matches'][0]['notice'])
    elif failure == 'wrong_type':
        comparison['matches'][0]['todo'] = comparison['matches'][0]['notice']
    elif failure == 'unrelated':
        run['read_proofs'][comparison['todos']['ref']]['goal_id'] = 'unrelated'
    elif failure == 'invalidated':
        run['invalidated_refs'] = [comparison['notices']['ref']]
    action = answer(comparison)
    if failure == 'no_comparison':
        action = parse_action({'kind': 'answer', 'goal_id': 'g', 'evidence': action.model_dump()['evidence']})
    elif failure == 'no_evidence':
        action.evidence = [action.evidence[0]]
    with pytest.raises(ValueError):
        outcomes().comparison_summary(run, action)


@pytest.mark.parametrize('right,expected', [('2026-09-08', '늦'), ('2026-09-09', '같'), ('2026-09-10', '이릅')])
def test_date_order_is_computed_from_registered_values(right, expected):
    run, _ = coverage_fixture()
    refs = read(run, {'kind': 'summarize_deadlines', 'goal_id': 'g'}, 'deadline_summary',
                {'deadlines': [{'id': 'a', 'title': '과제 A', 'dueAt': '2026-09-09'},
                               {'id': 'b', 'title': '과제 B', 'dueAt': right}]})['todo']
    comparison = {'kind': 'date_order', 'left': {'ref': refs[0], 'field': 'dueAt'},
                  'right': {'ref': refs[1], 'field': 'dueAt'}}
    summary = outcomes().comparison_summary(run, answer(comparison))
    assert '과제 A' in summary and '과제 B' in summary and expected in summary


def test_date_order_accepts_whole_fact_evidence_for_field_operands():
    run, _ = coverage_fixture()
    refs = read(run, {'kind': 'summarize_deadlines', 'goal_id': 'g'}, 'deadline_summary',
                {'deadlines': [{'id': 'a', 'title': '과제 A', 'dueAt': '2026-09-09'},
                               {'id': 'b', 'title': '과제 B', 'dueAt': '2026-09-10'}]})['todo']
    comparison = {'kind': 'date_order', 'left': {'ref': refs[0], 'field': 'dueAt'},
                  'right': {'ref': refs[1], 'field': 'dueAt'}}
    action = parse_action({'kind': 'answer', 'goal_id': 'g',
                           'evidence': [{'ref': refs[0]}, {'ref': refs[1]}],
                           'comparison': comparison})

    assert '더 이릅니다' in outcomes().comparison_summary(run, action)


def test_date_order_accepts_source_collection_as_operand_evidence():
    run, _ = coverage_fixture()
    collection = read(run, {'kind': 'summarize_deadlines', 'goal_id': 'g'}, 'deadline_summary',
                      {'deadlines': [{'id': 'a', 'title': '과제 A', 'dueAt': '2026-09-09'},
                                     {'id': 'b', 'title': '과제 B', 'dueAt': '2026-09-10'}]})
    comparison = {'kind': 'date_order', 'left': {'ref': collection['todo'][0], 'field': 'dueAt'},
                  'right': {'ref': collection['todo'][1], 'field': 'dueAt'}}
    action = parse_action({'kind': 'answer', 'goal_id': 'g',
                           'evidence': [{'ref': collection['read_result'][0]}],
                           'comparison': comparison})

    assert '더 이릅니다' in outcomes().comparison_summary(run, action)


def test_date_order_rejects_unknown_deadlines_and_mixed_precision():
    run = run_state('compare', False)
    refs = read(run, {'kind': 'resolve_todo', 'goal_id': 'g', 'query': '과제'}, 'todo_resolve',
                {'candidates': [{'id': 'a', 'title': 'A'}, {'id': 'b', 'title': 'B', 'dueAt': '2026-09-09'}]})['todo']
    with pytest.raises(ValueError):
        outcomes().comparison_summary(run, answer({'kind': 'date_order',
            'left': {'ref': refs[0], 'field': 'dueAt'}, 'right': {'ref': refs[1], 'field': 'dueAt'}}))


def test_condition_cannot_be_attached_to_read_or_create_goal():
    for kind in ('read', 'compare', 'create', 'unsupported'):
        with pytest.raises(ValueError):
            Goal.model_validate(run_state(kind)['goals'][0])


def test_model_query_cannot_replace_executed_lookup_query():
    run = run_state()
    refs = lookup(run, query='다른 과제')
    # Re-registering with a model action claiming the desired query cannot make
    # the actual compiled input match the immutable goal.
    outcomes().record_read_proof(run, parse_action({'kind': 'resolve_todo', 'goal_id': 'g', 'query': '과제'}),
                                run['results'][0]['refs'])
    with pytest.raises(ValueError):
        outcomes().no_change_summary(run, noop(refs['read_result'][0]))


@pytest.mark.parametrize('failure', ['missing_input', 'missing_action_id', 'source_mismatch', 'error'])
def test_read_registration_requires_engine_provenance(failure):
    run = run_state()
    lookup(run)
    record = run['results'][0]
    if failure == 'missing_input':
        record.pop('input')
    elif failure == 'missing_action_id':
        record.pop('actionId')
    elif failure == 'source_mismatch':
        record['actionId'] = 'other'
    else:
        record['output']['error'] = 'failed'
    with pytest.raises(ValueError):
        outcomes().record_read_proof(run, parse_action({'kind': 'resolve_todo', 'goal_id': 'g', 'query': '과제'}), record['refs'])


def test_condition_with_no_lookup_cannot_authorize_a_write():
    with pytest.raises(ValueError):
        outcomes().validate_mutation_condition(run_state(), parse_action({
            'kind': 'update_todo', 'goal_id': 'g', 'target': {'ref': 'raw-id'}, 'title': '수정'}))


def test_date_order_uses_accepted_notice_date_and_rejects_mixed_precision():
    run = run_state('compare', False)
    notice = read(run, {'kind': 'list_notices', 'goal_id': 'g'}, 'academic_list', {'candidates': [
        {'id': 'n', 'title': '장학금 신청', 'content': '2026년 9월 8일까지 제출'}]})['notice'][0]
    todo = read(run, {'kind': 'summarize_deadlines', 'goal_id': 'g'}, 'deadline_summary', {'deadlines': [
        {'id': 't', 'title': '신청 Todo', 'dueAt': '2026-09-09'}]})['todo'][0]
    store = FactStore(run['id'], run['facts'])
    scalar = accept_fact(store, notice, '2026-09-08', '2026년 9월 8일까지 제출')
    run['facts'] = store.snapshot()
    action = answer({'kind': 'date_order', 'left': {'ref': scalar, 'field': 'value'},
                     'right': {'ref': todo, 'field': 'dueAt'}})
    assert '더 이릅니다' in outcomes().comparison_summary(run, action)
    exact = read(run, {'kind': 'summarize_deadlines', 'goal_id': 'g'}, 'deadline_summary', {'deadlines': [
        {'id': 'exact', 'title': '시각 마감', 'dueAt': '2026-09-08T18:00:00+09:00'}]})['todo'][0]
    with pytest.raises(ValueError, match='precision'):
        outcomes().comparison_summary(run, answer({'kind': 'date_order',
            'left': {'ref': scalar, 'field': 'value'}, 'right': {'ref': exact, 'field': 'dueAt'}}))


def test_date_order_accepts_timezone_equivalent_instants():
    run = run_state('compare', False)
    refs = read(run, {'kind': 'summarize_deadlines', 'goal_id': 'g'}, 'deadline_summary', {'deadlines': [
        {'id': 'a', 'title': 'A', 'dueAt': '2026-09-08T18:00:00+09:00'},
        {'id': 'b', 'title': 'B', 'dueAt': '2026-09-08T09:00:00Z'}]})['todo']
    assert '같습니다' in outcomes().comparison_summary(run, answer({'kind': 'date_order',
        'left': {'ref': refs[0], 'field': 'dueAt'}, 'right': {'ref': refs[1], 'field': 'dueAt'}}))


def test_unsupported_semantic_comparison_cannot_claim_a_result():
    with pytest.raises(ValueError):
        parse_action({'kind': 'answer', 'goal_id': 'g', 'evidence': [{'ref': 'fact'}],
                      'comparison': {'kind': 'free_text', 'conclusion': '문제 없음'}})


def test_planner_collection_includes_library_todos_and_read_dependency_scope():
    run, comparison = coverage_fixture()
    run['goals'][0]['depends_on'] = ['lookup']
    run['goals'].append({'id': 'lookup', 'kind': 'read', 'description': '전체 시간표 조회'})
    todos = read(run, {'kind': 'list_planner', 'goal_id': 'lookup'}, 'planner_query',
                 {'plannerData': {'scheduled': [], 'library': [{'id': 't', 'title': '과제 제출'}]}})
    comparison['todos'] = {'ref': todos['read_result'][0]}
    comparison['matches'][0]['todo'] = {'ref': todos['todo'][0]}
    assert '장학금 신청' in outcomes().comparison_summary(run, answer(comparison))
