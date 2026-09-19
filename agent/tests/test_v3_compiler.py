from datetime import datetime

import pytest

NOW = datetime.fromisoformat('2026-09-07T09:00:00+09:00')


def test_missing_title_requests_input_without_inventing_value():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.models import parse_action

    compiled = compile_action(parse_action({'kind': 'create_todo', 'goal_id': 'g1'}), None, now=NOW)
    assert compiled.missing == ['title']
    assert compiled.step is None


def test_literal_title_compiles_to_existing_tool_contract():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.models import parse_action

    result = compile_action(parse_action({'kind': 'create_todo', 'goal_id': 'g1', 'title': '보고서', 'due_date': '2026-09-30'}), None, now=NOW)
    assert result.step.args == {'title': '보고서', 'dueDate': '2026-09-30', 'allDay': True}
    assert result.mutation
    assert result.step.input_bindings == []


def test_model_cannot_supply_raw_target_id():
    from pydantic import ValidationError
    from serinder_agent.v3.models import parse_action

    with pytest.raises(ValidationError):
        parse_action({'kind': 'delete_todo', 'goal_id': 'g1', 'target': 'todo-guessed'})


def test_schedule_without_date_or_duration_requests_missing_values():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.models import parse_action

    result = compile_action(parse_action({'kind': 'place_schedule', 'goal_id': 'g1'}), None, now=NOW)
    assert set(result.missing) == {'target', 'start', 'duration'}


def test_invalid_date_cannot_reach_backend():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.models import parse_action

    with pytest.raises(ValueError):
        compile_action(parse_action({'kind': 'create_todo', 'goal_id': 'g1', 'title': 'x', 'due_date': '2026-02-30'}), None, now=NOW)


def test_search_query_missing_is_clarify():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.models import parse_action

    result = compile_action(parse_action({'kind': 'search_notices', 'goal_id': 'g1'}), None, now=NOW)
    assert result.missing == ['query']


@pytest.mark.parametrize('kind', ['list_notices', 'search_notices'])
def test_notice_period_compiles_to_notice_contract_keys(kind):
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.models import parse_action

    raw = {
        'kind': kind, 'goal_id': 'notice',
        'period': {'kind': 'range', 'startDate': '2026-09-01', 'endDate': '2026-09-07'},
    }
    if kind == 'search_notices':
        raw['query'] = '장학금'

    compiled = compile_action(parse_action(raw), None, now=NOW)

    assert compiled.step.args['dateFrom'] == '2026-09-01T00:00:00+09:00'
    assert compiled.step.args['dateTo'] == '2026-09-07T23:59:59.999999+09:00'
    assert 'from' not in compiled.step.args and 'to' not in compiled.step.args


def test_target_id_field_is_treated_as_verified_todo_identity():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('target-id-field')
    target = facts.add('todo', {'id': 'todo-1', 'title': '과제'}, 'todo-query')
    action = parse_action({
        'kind': 'delete_todo', 'goal_id': 'delete',
        'target': {'ref': target, 'field': 'id'},
    })

    compiled = compile_action(
        action, facts, now=NOW, allowed_sources={'todo-query'},
    )

    assert compiled.step.args == {'itemId': 'todo-1'}


def test_notice_field_reference_is_treated_as_verified_notice_identity():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('notice-content-field')
    source = 'notice-search'
    notice = facts.add('notice', {'id': 'notice-1', 'title': '교육', 'content': '9월 30일까지'}, source)
    action = parse_action({
        'kind': 'read_notice', 'goal_id': 'notice',
        'notice': {'ref': notice, 'field': 'content'},
    })

    compiled = compile_action(action, facts, now=NOW, allowed_sources={source})

    assert compiled.step.args == {'noticeId': 'notice-1'}


def test_course_context_uses_registered_resolve_operation():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.models import parse_action
    result = compile_action(parse_action({'kind': 'course_context', 'goal_id': 'g1', 'course_name': '자료구조'}), None, now=NOW)
    assert result.step.operation.value == 'resolve'
    assert result.step.args == {'courseName': '자료구조'}


def test_nested_date_contract_rejects_legacy_fields():
    from serinder_agent.v3.models import parse_action
    with pytest.raises(ValueError):
        parse_action({'kind': 'list_planner', 'goal_id': 'g1', 'period': {'kind': 'week', 'weekOffset': 0, 'sourcePath': 'fake'}})


def test_unscoped_legacy_planner_read_still_requests_period():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.models import parse_action

    compiled = compile_action(
        parse_action({'kind': 'list_planner', 'goal_id': 'planner'}), None, now=NOW,
    )

    assert compiled.step is None
    assert compiled.missing == ['period']


def test_schedule_start_date_uses_seoul_day_not_input_offset_day():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.models import parse_action
    from serinder_agent.v3.facts import FactStore
    facts = FactStore('run')
    ref = facts.add('todo', {'id': 't1', 'title': '시차 확인'}, 'query')
    result = compile_action(parse_action({'kind': 'place_schedule', 'goal_id': 'g1', 'target': {'ref': ref},
        'start': '2026-09-08T23:00:00+00:00', 'duration': 30}), facts, now=NOW)
    assert result.step.args['date'] == '2026-09-09'
    assert result.step.args['start'] == '2026-09-09T08:00:00+09:00'


def test_schedule_analysis_accepts_unique_planner_from_its_read_result():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('planner-read-result')
    source = 'planner-query-action'
    planner_data = {'scheduled': [], 'library': [], 'from': '2026-09-07', 'to': '2026-09-09'}
    planner = facts.add('planner', planner_data, source)
    read_result = facts.add('read_result', {
        'tool': 'planner_query', 'plannerData': facts.resolve(planner),
    }, source)
    action = parse_action({
        'kind': 'analyze_schedule', 'goal_id': 'place',
        'planner': {'ref': read_result},
        'period': {'kind': 'range', 'startDate': '2026-09-07', 'endDate': '2026-09-09'},
        'duration': 30,
    })

    compiled = compile_action(action, facts, now=NOW)

    assert compiled.step.args['plannerData'] == facts.resolve(planner, kind='planner')


def test_read_result_cannot_canonicalize_a_typed_fact_outside_the_goal_scope():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('scoped-planner')
    source = 'other-goal-action'
    facts.add('planner', {'scheduled': [], 'library': []}, source)
    read_result = facts.add('read_result', {
        'tool': 'planner_query', 'plannerData': {'scheduled': [], 'library': []},
    }, source)
    action = parse_action({
        'kind': 'analyze_schedule', 'goal_id': 'current-goal',
        'planner': {'ref': read_result},
        'period': {'kind': 'range', 'startDate': '2026-09-07', 'endDate': '2026-09-09'},
    })

    with pytest.raises(ValueError, match='scoped planner'):
        compile_action(action, facts, now=NOW, allowed_sources={'current-goal-action'})


def test_direct_typed_fact_cannot_bypass_goal_source_scope():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('direct-scoped-planner')
    planner = facts.add('planner', {'scheduled': [], 'library': []}, 'other-goal-action')
    action = parse_action({
        'kind': 'analyze_schedule', 'goal_id': 'current-goal',
        'planner': {'ref': planner},
        'period': {'kind': 'range', 'startDate': '2026-09-07', 'endDate': '2026-09-09'},
    })

    with pytest.raises(ValueError, match='outside this goal scope'):
        compile_action(action, facts, now=NOW, allowed_sources={'current-goal-action'})


def test_direct_scalar_date_cannot_bypass_goal_source_scope():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('direct-scoped-date')
    deadline = facts.add('scalar', '2026-09-30', 'other-goal-action')
    action = parse_action({
        'kind': 'create_todo', 'goal_id': 'current-goal', 'title': '과제',
        'due_date': {'ref': deadline, 'field': 'value'},
    })

    with pytest.raises(ValueError, match='outside this goal scope'):
        compile_action(action, facts, now=NOW, allowed_sources={'current-goal-action'})


def test_confirmed_target_ref_is_allowed_across_a_declared_dependency():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('confirmed-target')
    target = facts.add('todo', {'id': 'created', 'title': '새 과제'}, 'create:create')
    action = parse_action({
        'kind': 'place_schedule', 'goal_id': 'place', 'target': {'ref': target},
        'start': '2026-09-09T14:00:00+09:00', 'duration': 30,
    })

    result = compile_action(
        action, facts, now=NOW, allowed_sources=set(), allowed_refs={target},
    )

    assert result.step.args['todoId'] == 'created'


def test_read_result_cannot_canonicalize_an_invalidated_typed_fact():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('invalidated-planner')
    source = 'planner-action'
    planner = facts.add('planner', {'scheduled': [], 'library': []}, source)
    read_result = facts.add('read_result', {
        'tool': 'planner_query', 'plannerData': {'scheduled': [], 'library': []},
    }, source)
    action = parse_action({
        'kind': 'analyze_schedule', 'goal_id': 'g1', 'planner': {'ref': read_result},
        'period': {'kind': 'range', 'startDate': '2026-09-07', 'endDate': '2026-09-09'},
    })

    with pytest.raises(ValueError, match='valid planner'):
        compile_action(action, facts, now=NOW, allowed_sources={source}, invalidated_refs={planner})


@pytest.mark.parametrize('kind', ['create_todo', 'update_todo'])
@pytest.mark.parametrize('due,expected,all_day', [
    ({'kind': 'explicit', 'date': '2026-09-30', 'time': '23:59'}, '2026-09-30T23:59:00+09:00', False),
    ({'kind': 'relative_day', 'dayOffset': 1, 'time': '00:00'}, '2026-09-08T00:00:00+09:00', False),
    ('2026-09-30T18:04:05.123456Z', '2026-10-01T03:04:05.123456+09:00', False),
    ('2026-09-30T23:59:00+09:00', '2026-09-30T23:59:00+09:00', False),
    ({'kind': 'explicit', 'date': '2026-09-30'}, '2026-09-30', True),
    ('2026-09-30', '2026-09-30', True),
])
def test_deadline_precision_and_all_day_are_bound_before_approval(kind, due, expected, all_day):
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('deadline-run')
    target = facts.add('todo', {'id': 't1', 'title': '과제'}, 'query')
    action = {'kind': kind, 'goal_id': 'g1', 'title': '과제', 'due_date': due}
    if kind == 'update_todo':
        action['target'] = {'ref': target}
    result = compile_action(parse_action(action), facts, now=NOW)

    assert result.step.args['dueDate'] == expected
    assert result.step.args['allDay'] is all_day
    assert result.step.requires_approval


def test_referenced_deadline_keeps_its_time_precision():
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('deadline-reference')
    due = facts.add('scalar', '2026-09-30T14:59:00Z', 'notice')
    action = parse_action({'kind': 'create_todo', 'goal_id': 'g', 'title': '과제',
                          'due_date': {'ref': due, 'field': 'value'}})
    args = compile_action(action, facts, now=NOW).step.args
    assert args['dueDate'] == '2026-09-30T23:59:00+09:00'
    assert args['allDay'] is False


@pytest.mark.parametrize('kind', ['create_todo', 'update_todo'])
def test_omitted_deadline_does_not_invent_all_day_override(kind):
    from serinder_agent.v3.compiler import compile_action
    from serinder_agent.v3.facts import FactStore
    from serinder_agent.v3.models import parse_action

    facts = FactStore('no-deadline')
    target = facts.add('todo', {'id': 't1', 'title': '과제'}, 'query')
    action = {'kind': kind, 'goal_id': 'g', 'title': '새 제목'}
    if kind == 'update_todo':
        action['target'] = {'ref': target}
    args = compile_action(parse_action(action), facts, now=NOW).step.args
    assert 'dueDate' not in args
    assert 'allDay' not in args
