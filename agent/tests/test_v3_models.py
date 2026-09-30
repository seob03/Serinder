import pytest


def test_goal_revision_is_scoped_and_defaults_to_reselection():
    from serinder_agent.v3 import models
    assert hasattr(models, 'GoalRevision'), 'GoalRevision contract is missing'
    revision = models.GoalRevision.model_validate({'goals': [
        {'id': 'move', 'kind': 'delete', 'description': '선택한 Todo 삭제', 'depends_on': ['completed']},
    ]})
    assert revision.target_behavior == 'reselect'
    assert revision.goals[0].depends_on == ['completed']
    with pytest.raises(ValueError, match='dependency'):
        models.GoalPlan.model_validate({'goals': revision.goals})


@pytest.mark.parametrize('invalid', [
    {'goals': []},
    {'goals': [{'id': str(i), 'kind': 'read', 'description': '조회'} for i in range(13)]},
    {'goals': [{'id': 'g', 'kind': 'read', 'description': '조회'}] * 2},
    {'target_behavior': 'guess'}, {'target_id': 'forged'}, {'approved': True},
    {'goals': [{'id': 'g', 'kind': 'delete', 'description': '삭제', 'target': {'ref': 'forged'}}]},
])
def test_goal_revision_rejects_invalid_scope_and_engine_owned_fields(invalid):
    from serinder_agent.v3 import models
    assert hasattr(models, 'GoalRevision'), 'GoalRevision contract is missing'
    with pytest.raises(ValueError):
        models.GoalRevision.model_validate({
            'goals': [{'id': 'g', 'kind': 'delete', 'description': '삭제'}], **invalid,
        })
from pydantic import ValidationError


def test_typed_actions_reject_legacy_plan_fields():
    from serinder_agent.v3.models import parse_action

    for field, value in [('args', {'description': 'x'}), ('inputBindings', []), ('steps', []), ('sourcePath', 'free_slots[0].start')]:
        with pytest.raises(ValidationError):
            parse_action({'kind': 'create_todo', 'goal_id': 'g1', field: value})


def test_action_fields_depend_on_operation():
    from serinder_agent.v3.models import parse_action

    action = parse_action({'kind': 'create_todo', 'goal_id': 'g1', 'title': '보고서'})
    assert action.title == '보고서'
    with pytest.raises(ValidationError):
        parse_action({'kind': 'delete_todo', 'goal_id': 'g1', 'title': '보고서'})


def test_reference_is_not_an_arbitrary_path():
    from serinder_agent.v3.models import Reference

    with pytest.raises(ValidationError):
        Reference(ref='run:slot:1', field='free_slots[0].start')


def test_goals_require_concrete_obligations_and_unique_ids():
    from serinder_agent.v3.models import GoalPlan

    with pytest.raises(ValidationError):
        GoalPlan.model_validate({'goals': [{'id': 'g1', 'description': '처리', 'kind': 'create'}] * 2})


@pytest.mark.parametrize('schedule', [
    {'target_intent': 'new', 'title': None},
    {'target_intent': 'existing', 'query': None},
])
def test_schedule_context_can_preserve_target_intent_while_a_slot_is_missing(schedule):
    from serinder_agent.v3.models import GoalPlan

    plan = GoalPlan.model_validate({'goals': [{
        'id': 'schedule', 'description': '일정 등록', 'kind': 'place', 'schedule': schedule,
    }]})

    assert plan.goals[0].schedule.target_intent == schedule['target_intent']
def test_goal_dependencies_must_reference_existing_acyclic_goals():
    from serinder_agent.v3.models import GoalPlan
    import pytest
    plan = GoalPlan(goals=[
        {'id': 'create', 'kind': 'create', 'description': '생성'},
        {'id': 'place', 'kind': 'place', 'description': '배치', 'depends_on': ['create']},
    ])
    assert plan.goals[1].depends_on == ['create']
    with pytest.raises(ValueError):
        GoalPlan(goals=[{'id': 'g', 'kind': 'read', 'description': '조회', 'depends_on': ['absent']}])
    with pytest.raises(ValueError):
        GoalPlan(goals=[{'id': 'g', 'kind': 'read', 'description': '조회', 'depends_on': ['g']}])
