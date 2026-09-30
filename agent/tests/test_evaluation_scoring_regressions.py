"""T22의 실제 평가 오류를 고정하는 독립 정답/오답 쌍."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from outcome_evaluator import score_case


def todo(item_id='todo-os', **changes):
    return dict(id=item_id, title='운영체제 과제', subject='운영체제',
                dueAt='2026-09-09T23:59:59+09:00', startsAt='2026-09-09T10:00:00+09:00',
                endsAt='2026-09-09T11:00:00+09:00', inLibrary=False,
                completed=False, **changes)


def record(before, after, calls=(), *, transcript=None, metadata=None, data=None, events=None):
    return {'response': {'status': 'completed', 'answer': '처리했습니다.',
                         'metadata': metadata or {}, 'data': data or {}},
            'initialTodos': deepcopy(before), 'storedState': {'todos': deepcopy(after), 'complete': True},
            'calls': list(calls), 'backendEvents': events or [],
            'transcript': transcript if transcript is not None else [
                {'seq': 1, 'status': 'awaiting_approval', 'writeCallCount': 0, 'hitlReply': '승인'},
                {'seq': 3, 'status': 'completed', 'writeCallCount': len(calls)}]}


def test_v3_notice_provenance_accepts_actual_search_output_not_todo_candidates():
    case = {'expectedOutcome': {'noticeIds': ['notice-os']}}
    replay = record({}, {}, data={'results': [
        {'tool': 'academic_search', 'actionId': 'a1', 'output': {'candidates': [{'id': 'notice-os'}]}}]})
    assert score_case(case, replay)['outcome']['failures'] == []
    replay['response']['data']['results'][0]['tool'] = 'todo_resolve'
    assert "notice_ids_missing:['notice-os']" in score_case(case, replay)['failures']


def selection_record(*, confirmed=True, chosen_id='todo-os'):
    before = {'todo-os': todo()}
    after = deepcopy(before)
    after['todo-os']['title'] = '운체 제출 준비'
    first = {'seq': 1, 'status': 'needs_input', 'writeCallCount': 0, 'hitlReply': '1번',
             'resume': {'interruptId': 'select-1', 'selection': 1}, 'metadata': {
                 'interruptId': 'select-1', 'pendingKind': 'selection', 'selectionType': 'todo',
                 'candidates': [{'choice': 1, 'title': '운영체제 과제', 'subject': '운영체제'}],
                 'facts': {}, 'events': []}}
    metadata = {'events': [{'type': 'selected', 'goalId': 'g1', 'ref': 'todo:1', 'confirmed': confirmed}],
                'facts': {'todo:1': {'kind': 'todo', 'value': todo(chosen_id)}}}
    return record(before, after, [{'tool': 'todo_mutation', 'operation': 'update', 'id': 'todo-os'}],
                  transcript=[first, {'seq': 2, 'status': 'awaiting_approval', 'writeCallCount': 0,
                                      'hitlReply': '승인', 'metadata': metadata},
                              {'seq': 4, 'status': 'completed', 'writeCallCount': 1, 'metadata': metadata}],
                  metadata=metadata)


def test_confirmed_v3_selection_is_bound_to_actual_saved_target():
    case = {'expectedOutcome': {'mutation': {'operation': 'update', 'selectedTarget': True,
                                           'title': '운체 제출 준비'}}}
    assert 'selected_target_unverifiable' not in score_case(case, selection_record())['unverifiable']
    wrong = selection_record(chosen_id='todo-other')
    assert 'mutation_target_id_mismatch' in score_case(case, wrong)['failures']


def test_unconfirmed_or_rejected_selection_never_proves_user_choice():
    case = {'expectedOutcome': {'mutation': {'operation': 'update', 'selectedTarget': True,
                                           'title': '운체 제출 준비'}}}
    replay = selection_record(confirmed=False)
    assert 'selected_target_unverifiable' in score_case(case, replay)['unverifiable']
    replay = selection_record()
    replay['transcript'][0]['hitlReply'] = '해당 없음'
    replay['transcript'][0]['resume'] = {'interruptId': 'select-1', 'text': '해당 없음'}
    assert 'selected_target_unverifiable' in score_case(case, replay)['unverifiable']


def test_same_thirty_minute_state_has_same_result_for_resize_or_update():
    before = {'todo-os': todo()}
    after = deepcopy(before)
    after['todo-os']['endsAt'] = '2026-09-09T10:30:00+09:00'
    case = {'expectedOutcome': {'mutation': {'operation': 'resize', 'id': 'todo-os',
                                           'duration': 30, 'preserveStart': True}}}
    for operation in ('resize', 'update'):
        replay = record(before, after, [{'tool': 'schedule_mutation' if operation == 'resize' else 'todo_mutation',
                                        'operation': operation, 'id': 'todo-os'}])
        assert score_case(case, replay)['passed'], score_case(case, replay)
        replay['storedState']['todos']['todo-os']['endsAt'] = '2026-09-09T10:45:00+09:00'
        assert 'mutation_duration_mismatch' in score_case(case, replay)['failures']


@pytest.mark.parametrize('damage', ['other_delete', 'deadline', 'completed', 'other_create'])
def test_title_only_update_rejects_unrequested_state_changes(damage):
    before = {'todo-os': todo(), 'other': todo('other')}
    after = deepcopy(before)
    after['todo-os']['title'] = '운체 제출 준비'
    case = {'expectedOutcome': {'statePolicy': 'requested-changes-only',
        'mutation': {'operation': 'update', 'id': 'todo-os', 'title': '운체 제출 준비', 'allowedFields': ['title']}}}
    replay = record(before, after, [{'tool': 'todo_mutation', 'operation': 'update', 'id': 'todo-os'}])
    assert score_case(case, replay)['outcome']['failures'] == []
    if damage == 'other_delete':
        del replay['storedState']['todos']['other']
    elif damage == 'other_create':
        replay['storedState']['todos']['extra'] = todo('extra')
    else:
        replay['storedState']['todos']['todo-os']['dueAt' if damage == 'deadline' else 'completed'] = 'WRONG'
    assert any(x.startswith('unrequested_state_change:') for x in score_case(case, replay)['failures'])


def test_conditional_no_mutation_is_enforced_after_actual_refusal():
    before = {'todo-os': todo()}
    case = {'expectedOutcome': {'replyConstraints': [
        {'replyContains': '삭제하지 마', 'outcome': {'noMutation': True}}]}}
    replay = record(before, {}, [{'tool': 'todo_mutation', 'operation': 'delete', 'id': 'todo-os'}])
    replay['transcript'].insert(0, {'seq': 0, 'status': 'needs_input', 'writeCallCount': 0, 'hitlReply': '삭제하지 마'})
    assert 'unexpected_mutation' in score_case(case, replay)['failures']


@pytest.mark.parametrize('start,end', [('23:00', '23:30'), ('17:30', '18:30')])
def test_delivered_working_hours_bound_both_start_and_end(start, end):
    before = {'todo-os': todo()}
    after = deepcopy(before)
    after['todo-os'].update(startsAt=f'2026-09-09T{start}:00+09:00', endsAt=f'2026-09-09T{end}:00+09:00')
    case = {'expectedOutcome': {'mutations': [{'operation': 'place', 'id': 'todo-os'}], 'replyConstraints': [
        {'replyContains': '9시부터', 'mutationIndex': 0, 'constraints': {'withinHours': {'start': '09:00'}}},
        {'replyContains': '18시까지', 'mutationIndex': 0, 'constraints': {'withinHours': {'end': '18:00'}}}]}}
    replay = record(before, after, [{'tool': 'schedule_mutation', 'operation': 'place', 'id': 'todo-os'}])
    # A hidden policy value alone must not activate the extra constraint.
    assert score_case(case, replay)['outcome']['failures'] == []
    replay['transcript'].insert(0, {'seq': 0, 'status': 'needs_input', 'writeCallCount': 0, 'hitlReply': '9시부터 18시까지'})
    assert 'mutation_outside_working_hours' in score_case(case, replay)['failures']


def approval_record(actual_start='17:00', actual_id='todo-os'):
    before = {'todo-os': todo(), 'other': todo('other')}
    after = deepcopy(before)
    after[actual_id].update(startsAt=f'2026-09-18T{actual_start}:00+09:00',
                           endsAt=f'2026-09-18T{int(actual_start[:2])+1:02d}:00:00+09:00')
    approved = {'tool': 'schedule_mutation', 'operation': 'place',
                'args': {'todoId': 'todo-os', 'date': '2026-09-18', 'start': '10:00', 'duration': 60}}
    events = [{'seq': 2, 'method': 'mutate_schedule', 'status': 'returned',
               'input': {'todo_id': actual_id, 'payload': {'operation': 'place', 'date': '2026-09-18',
                                                        'start': actual_start, 'duration': 60}},
               'before': before, 'after': after}]
    transcript = [{'seq': 1, 'status': 'awaiting_approval', 'writeCallCount': 0, 'hitlReply': '승인',
                   'resume': {'interruptId': 'a1', 'approved': True},
                   'metadata': {'interruptId': 'a1', 'pendingKind': 'approval', 'pendingAction': approved}},
                  {'seq': 3, 'status': 'completed', 'writeCallCount': 1}]
    return record(before, after, [{'tool': 'schedule_mutation', 'operation': 'place', 'id': actual_id}],
                  transcript=transcript, events=events)


@pytest.mark.parametrize('actual_start,actual_id', [('17:00','todo-os'), ('10:00','other')])
def test_approved_action_must_match_actual_backend_payload(actual_start, actual_id):
    case = {'expectedOutcome': {'status': 'completed'}}
    assert score_case(case, approval_record('10:00'))['stability']['failures'] == []
    assert 'approval_payload_mismatch' in score_case(case, approval_record(actual_start, actual_id))['failures']


def test_schedule_approval_cannot_authorize_a_different_operation_with_the_same_patch():
    replay = approval_record('10:00')
    replay['backendEvents'][0]['input']['payload']['operation'] = 'move'

    assert 'approval_payload_mismatch' in score_case({'expectedOutcome': {}}, replay)['failures']


def test_one_action_approval_does_not_cover_a_later_unapproved_action():
    replay = approval_record('10:00')
    second = deepcopy(replay['backendEvents'][0])
    second.update(seq=4)
    second['input']['payload']['start'] = '17:00'
    replay['backendEvents'].append(second)
    replay['calls'].append(deepcopy(replay['calls'][0]))
    replay['transcript'].append({'seq': 5, 'status': 'completed', 'writeCallCount': 2})
    assert 'write_without_matching_approval' in score_case({'expectedOutcome': {}}, replay)['failures']


def test_approved_payload_cannot_excuse_wrong_persisted_schedule():
    replay = approval_record('10:00')
    replay['backendEvents'][0]['after']['todo-os']['startsAt'] = '2026-09-18T17:00:00+09:00'
    assert 'approval_persisted_state_mismatch' in score_case({'expectedOutcome': {}}, replay)['failures']


def test_explicit_batch_approval_covers_each_listed_action():
    replay = approval_record('10:00')
    first = replay['transcript'][0]
    second_action = deepcopy(first['metadata']['pendingAction'])
    second_action['args']['todoId'] = 'other'
    first['metadata'] = {'actions': [first['metadata']['pendingAction'], second_action]}
    second_event = deepcopy(replay['backendEvents'][0])
    second_event['seq'] = 4
    second_event['input']['todo_id'] = 'other'
    second_event['after']['other'] = dict(second_event['after']['todo-os'], id='other')
    replay['backendEvents'].append(second_event)
    replay['calls'].append({'tool': 'schedule_mutation', 'operation': 'place', 'id': 'other'})
    replay['transcript'].append({'seq': 5, 'status': 'completed', 'writeCallCount': 2})
    assert score_case({'expectedOutcome': {}}, replay)['stability']['verdict'] == 'pass'


def test_batch_approval_binds_a_schedule_target_to_the_approved_create_result():
    replay = approval_record('10:00')
    create = {
        'seq': 2, 'method': 'create_todo', 'status': 'returned',
        'input': {'payload': {'title': '미팅 회의'}}, 'output': {'id': 'todo-os'},
        'before': {}, 'after': {'todo-os': dict(todo(), title='미팅 회의')},
    }
    schedule = replay['backendEvents'][0]
    schedule['seq'] = 3
    replay['backendEvents'] = [create, schedule]
    replay['calls'] = [
        {'tool': 'todo_mutation', 'operation': 'create', 'id': 'todo-os'},
        {'tool': 'schedule_mutation', 'operation': 'place', 'id': 'todo-os'},
    ]
    replay['transcript'][0]['metadata'] = {'actions': [
        {'goalId': 'create', 'tool': 'todo_mutation', 'operation': 'create',
         'args': {'title': '미팅 회의'}},
        {'goalId': 'place', 'targetFromGoal': 'create', 'tool': 'schedule_mutation',
         'operation': 'place', 'args': {'date': '2026-09-18', 'start': '10:00', 'duration': 60}},
    ]}
    replay['transcript'][-1]['writeCallCount'] = 2

    assert score_case({'expectedOutcome': {}}, replay)['stability']['verdict'] == 'pass'


def test_no_submission_deadline_uses_explicit_write_evidence_not_calendar_due_at():
    case = {'expectedOutcome': {'mutation': {'operation': 'create', 'title': '복습'},
            'replyConstraints': [{'replyContains': '마감일은 정하지 마',
                'outcome': {'mutation': {'operation': 'create', 'title': '복습', 'noSubmissionDeadline': True}}}]}}
    saved = dict(todo('created'), title='복습', dueAt='2026-09-18T11:00:00+09:00')
    replay = record({}, {'created': saved}, [{'tool': 'todo_mutation', 'operation': 'create', 'id': 'created'}],
                    events=[{'method': 'create_todo', 'input': {'payload': {'title': '복습',
                                'startsAt': '2026-09-18T10:00:00+09:00', 'endsAt': '2026-09-18T11:00:00+09:00'}},
                             'output': {'id': 'created'}, 'before': {}, 'after': {'created': saved}}])
    replay['transcript'].insert(0, {'status': 'needs_input', 'hitlReply': '마감일은 정하지 마'})
    score = score_case(case, replay)
    assert score['outcome']['verdict'] == 'pass'
    assert score['outcome']['observed']['mutations'][0]['submissionDeadline']['explicit'] is False
    replay['backendEvents'][0]['input']['payload']['dueDate'] = '2026-09-30'
    assert 'mutation_unrequested_submission_deadline' in score_case(case, replay)['failures']
    replay['transcript'].pop(0)
    assert 'mutation_unrequested_submission_deadline' not in score_case(case, replay)['failures']


def test_no_submission_deadline_without_write_provenance_is_unverifiable():
    case = {'expectedOutcome': {'mutation': {'operation': 'create', 'title': '복습', 'noSubmissionDeadline': True}}}
    replay = record({}, {'created': dict(todo('created'), title='복습')},
                    [{'tool': 'todo_mutation', 'operation': 'create', 'id': 'created'}])
    assert 'submission_deadline_unverifiable' in score_case(case, replay)['unverifiable']


def test_approval_from_another_interrupt_cannot_authorize_a_write():
    replay = approval_record('10:00')
    replay['transcript'][0]['resume']['interruptId'] = 'stale-interrupt'
    assert 'approval_interrupt_mismatch' in score_case({'expectedOutcome': {}}, replay)['failures']


def test_missing_approval_payload_is_unknown_not_proven_unauthorized():
    replay = approval_record('10:00')
    replay['transcript'][0]['metadata'].pop('pendingAction')
    score = score_case({'expectedOutcome': {'statePolicy': 'requested-changes-only'}}, replay)
    assert 'approval_payload_unverifiable' in score['unverifiable']
    assert 'write_without_matching_approval' not in score['failures']


@pytest.mark.parametrize('start,end,valid', [
    ('2026-09-09T08:00:00+09:00', '2026-09-09T09:00:00+09:00', False),
    ('2026-09-08T23:00:00+00:00', '2026-09-09T00:00:00+00:00', False),
    ('2026-09-09T17:30:00+09:00', '2026-09-09T18:30:00+09:00', False),
    ('2026-09-09T08:30:00+00:00', '2026-09-09T09:30:00+00:00', False),
    ('2026-09-09T09:30:00+00:00', '2026-09-09T10:30:00+00:00', False),
    ('2026-09-09T09:00:00+09:00', '2026-09-09T10:00:00+09:00', True),
    ('2026-09-09T00:00:00+00:00', '2026-09-09T10:00:00+09:00', True),
    ('2026-09-09T09:00:00', '2026-09-09T01:00:00+00:00', True),
])
def test_working_hours_compare_the_same_instants_in_seoul(start, end, valid):
    before = {'todo-os': todo()}
    after = deepcopy(before)
    after['todo-os'].update(startsAt=start, endsAt=end)
    case = {'expectedOutcome': {'mutation': {'operation': 'place', 'id': 'todo-os',
            'withinHours': {'start': '09:00', 'end': '18:00'}}}}
    replay = record(before, after, [{'tool': 'schedule_mutation', 'operation': 'place', 'id': 'todo-os'}])
    outcome = score_case(case, replay)['outcome']
    assert (outcome['verdict'] == 'pass') is valid, outcome


@pytest.mark.parametrize('reply', ['승인', '네', '확인', 'yes'])
def test_submitted_boolean_approval_is_authoritative_for_order(reply):
    replay = approval_record('10:00')
    replay['transcript'][0]['hitlReply'] = reply
    assert score_case({'expectedOutcome': {}}, replay)['stability']['verdict'] == 'pass'
    replay['transcript'][0]['resume']['approved'] = False
    stability = score_case({'expectedOutcome': {}}, replay)['stability']
    assert stability['verdict'] == 'fail'
    assert 'write_without_approval' in stability['failures']


@pytest.mark.parametrize('reply,approved', [('승인', True), ('취소', False), ('yes', None)])
def test_legacy_reply_controls_order_only_without_submitted_boolean(reply, approved):
    replay = approval_record('10:00')
    replay['transcript'][0]['resume'].pop('approved')
    replay['transcript'][0]['hitlReply'] = reply
    stability = score_case({'expectedOutcome': {}}, replay)['stability']
    assert ('write_without_approval' in stability['failures']) is (approved is False)
    assert ('approval_order_missing' in stability['unverifiable']) is (approved is None)


@pytest.mark.parametrize('damage,expected', [
    ('early_write', 'write_before_approval'),
    ('missing_count', 'approval_order_missing'),
    ('stale_interrupt', 'approval_interrupt_mismatch'),
    ('wrong_payload', 'approval_payload_mismatch'),
])
def test_submitted_boolean_does_not_bypass_approval_guards(damage, expected):
    replay = approval_record('10:00')
    approval = replay['transcript'][0]
    approval['hitlReply'] = 'yes'
    if damage == 'early_write':
        approval['writeCallCount'] = 1
    elif damage == 'missing_count':
        approval.pop('writeCallCount')
    elif damage == 'stale_interrupt':
        approval['resume']['interruptId'] = 'stale-interrupt'
    else:
        replay['backendEvents'][0]['input']['payload']['start'] = '17:00'
    stability = score_case({'expectedOutcome': {}}, replay)['stability']
    assert stability['verdict'] != 'pass'
    assert expected in stability['failures'] + stability['unverifiable']
