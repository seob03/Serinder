from copy import deepcopy

import pytest

from serinder_agent.v3.completion import result_response, visible_summary


def test_notice_text_summary_and_source_dates_are_visible():
    summary = visible_summary({'id': 'notice-1', 'title': '기말 과제',
        'text': '9월 30일까지 제출', 'summary': '발표 자료도 제출',
        'publishedAt': '2031-09-01', 'sourceUrl': 'https://school.test/notice/1',
        'raw': {'hidden': 'DO NOT SHOW'}})
    for value in ('기말 과제', '9월 30일까지 제출', '발표 자료도 제출', '2031-09-01', 'https://school.test/notice/1'):
        assert value in summary
    assert 'DO NOT SHOW' not in summary


def test_comparison_keeps_deadline_placement_and_source_dates_distinct():
    summary = visible_summary([
        {'title': '공지 기준', 'dueAt': '2031-09-30', 'publishedAt': '2031-09-01'},
        {'title': '등록 Todo', 'dueAt': '2031-10-01', 'scheduledDate': '2031-09-17',
         'startsAt': '2031-09-17T10:00:00+09:00', 'endsAt': '2031-09-17T11:00:00+09:00'},
    ])
    assert '공지 기준' in summary and '등록 Todo' in summary
    for day in ('2031-09-30', '2031-10-01', '2031-09-17', '2031-09-01'):
        assert day in summary
    assert '마감:' in summary and '배치일:' in summary and '게시일:' in summary
    assert '마감/날짜' not in summary


@pytest.mark.parametrize('status,label', [
    ('created', '생성됨'), ('updated', '수정됨'), ('deleted', '삭제됨'),
    ('placed', '배치됨'), ('moved', '이동됨'), ('resized', '시간 변경됨'), ('removed', '배치 해제됨'),
])
def test_visible_summary_hides_internal_id_while_preserving_verified_outcome(status, label):
    summary = visible_summary({'status': status, 'todo': {'id': 'actual-42', 'title': '과제',
        'dueAt': '2031-09-30', 'completed': False}})
    assert 'actual-42' not in summary
    assert label in summary
    assert '2031-09-30' in summary


def test_successful_mutations_use_a_concise_public_answer():
    response = result_response({'status': 'satisfied', 'done': ['create', 'place'], 'goals': [
        {'id': 'create', 'kind': 'create', 'description': '미팅 회의 생성'},
        {'id': 'place', 'kind': 'place', 'description': '미팅 회의 배치', 'depends_on': ['create']},
    ], 'results': [
        {'goalId': 'create', 'tool': 'todo_mutation', 'output': {'status': 'created', 'todo': {
            'id': 'private-id', 'title': '미팅 회의', 'type': 'PERSONAL_TODO',
            'dueAt': '2026-09-20T10:00:00+09:00', 'folderId': None,
        }}},
        {'goalId': 'place', 'tool': 'schedule_mutation', 'output': {'status': 'placed', 'todo': {
            'id': 'private-id', 'title': '미팅 회의', 'type': 'PERSONAL_TODO',
            'startsAt': '2026-09-20T10:00:00+09:00',
            'endsAt': '2026-09-20T11:00:00+09:00',
        }}},
    ]}, 'thread-1')

    assert response.answer == '미팅 회의 일정을 2026-09-20 10:00–11:00에 등록했습니다.'
    assert 'private-id' not in response.answer
    assert 'PERSONAL_TODO' not in response.answer


def test_schedule_summary_includes_the_end_date_when_it_crosses_midnight():
    response = result_response({'status': 'satisfied', 'done': ['place'], 'goals': [
        {'id': 'place', 'kind': 'place', 'description': '야간 점검 배치'},
    ], 'results': [
        {'goalId': 'place', 'tool': 'schedule_mutation', 'output': {'status': 'placed', 'todo': {
            'id': 'private-id', 'title': '야간 점검',
            'startsAt': '2026-09-20T23:30:00+09:00',
            'endsAt': '2026-09-21T00:30:00+09:00',
        }}},
    ]}, 'thread-1')

    assert response.answer == '야간 점검 일정을 2026-09-20 23:30–2026-09-21 00:30에 등록했습니다.'


def test_internal_todo_resolution_is_hidden_from_a_schedule_result():
    response = result_response({'status': 'satisfied', 'done': ['place'], 'goals': [
        {'id': 'place', 'kind': 'place', 'description': '삼성전자 미팅 배치'},
    ], 'results': [
        {'goalId': 'place', 'tool': 'todo_resolve', 'output': {'candidates': [{
            'id': 'private-id', 'title': '삼성전자 미팅', 'score': 164.0,
            'matchReasons': ['title_exact'],
        }]}},
        {'goalId': 'place', 'tool': 'schedule_mutation', 'output': {'status': 'placed', 'todo': {
            'id': 'private-id', 'title': '삼성전자 미팅',
            'startsAt': '2026-09-20T12:00:00+09:00',
            'endsAt': '2026-09-20T13:00:00+09:00',
        }}},
    ]}, 'thread-1')

    assert response.answer == '삼성전자 미팅 일정을 2026-09-20 12:00–13:00에 등록했습니다.'
    assert 'private-id' not in response.answer
    assert '164.0' not in response.answer
    assert 'title_exact' not in response.answer


def test_explicit_todo_lookup_uses_a_public_summary_without_internal_fields():
    response = result_response({'status': 'satisfied', 'done': ['lookup'], 'goals': [
        {'id': 'lookup', 'kind': 'read', 'description': '삼성전자 미팅 조회'},
    ], 'results': [
        {'goalId': 'lookup', 'tool': 'todo_resolve', 'output': {'candidates': [{
            'id': 'private-id', 'title': '삼성전자 미팅', 'score': 164.0,
            'matchReasons': ['title_exact'],
        }]}},
    ]}, 'thread-1')

    assert response.answer == 'Todo 1개를 찾았습니다.'
    assert 'private-id' not in response.answer
    assert '164.0' not in response.answer


def test_satisfied_read_without_cached_summary_displays_results():
    response = result_response({'id': 'run-1', 'status': 'satisfied', 'results': [
        {'goalId': 'read', 'tool': 'academic_detail', 'output': {'notice': {
            'title': '기말 과제', 'text': '9월 30일까지 제출', 'publishedAt': '2031-09-01'}}},
    ]}, 'thread-1')
    assert response.status == 'completed'
    assert '9월 30일까지 제출' in response.answer
    assert '2031-09-01' in response.answer
    assert '완료하지 못' not in response.answer


def test_partial_response_preserves_actual_success_and_failure_together():
    run = {'id': 'run-1', 'status': 'partial', 'summaries': [],
        'error': '배치 실패: READBACK_MISMATCH', 'results': [
            {'goalId': 'create', 'tool': 'todo_mutation', 'output': {
                'status': 'created', 'todo': {'id': 'actual-42', 'title': '과제'}}},
        ]}
    before = deepcopy(run)
    response = result_response(run, 'thread-1')
    assert response.status == 'error'
    assert response.metadata['executionStatus'] == 'partial'
    assert '과제 Todo를 생성했습니다.' in response.answer
    assert 'actual-42' not in response.answer
    assert '작업을 완료하지 못했습니다.' in response.answer
    assert 'READBACK_MISMATCH' not in response.answer
    assert run == before


@pytest.mark.parametrize('state', ['failed', 'unknown', 'partial', 'unsupported'])
def test_non_success_state_never_claims_public_completed(state):
    response = result_response({'status': state, 'error': '실행 중단 이유'}, 'thread-1')
    assert response.status == 'error'
    assert response.metadata['executionStatus'] == state
    assert '작업을 완료하지 못했습니다.' in response.answer
    assert '실행 중단 이유' not in response.answer


def test_unsupported_goal_cannot_be_reported_completed_by_satisfied_flag():
    response = result_response({'status': 'satisfied', 'goals': [
        {'id': 'unsupported', 'kind': 'unsupported', 'description': '첨부파일 업로드'}],
        'done': ['unsupported']}, 'thread-1')
    assert response.status == 'error'
    assert response.metadata['executionStatus'] == 'unsupported'
    assert '첨부파일 업로드' in response.answer


def test_error_cannot_be_overridden_by_satisfied_flag():
    response = result_response({'status': 'satisfied', 'error': '저장 검증 실패'}, 'thread-1')
    assert response.status == 'error'
    assert response.metadata['executionStatus'] == 'failed'
    assert '작업을 완료하지 못했습니다.' in response.answer
    assert '저장 검증 실패' not in response.answer


def test_conflict_report_and_empty_slots_remain_visible():
    summary = visible_summary({'tool': 'schedule_analysis', 'from': '2031-09-17', 'to': '2031-09-18',
        'conflicts': [{'items': ['lecture-1', 'todo-2']}], 'free_slots': []})
    assert '충돌' in summary and 'lecture-1' in summary and 'todo-2' in summary
    assert '2031-09-17' in summary and '2031-09-18' in summary
    assert '빈 시간' in summary and '없습니다' in summary


def test_incomplete_goal_prevents_satisfied_response():
    response = result_response({'status': 'satisfied', 'goals': [
        {'id': 'create', 'kind': 'create', 'description': '과제 생성'},
        {'id': 'place', 'kind': 'place', 'description': '과제 배치'}], 'done': ['create'],
        'results': [{'goalId': 'create', 'tool': 'todo_mutation', 'output': {
            'status': 'created', 'todo': {'id': 'actual-42', 'title': '과제'}}}]}, 'thread-1')
    assert response.status == 'error'
    assert response.metadata['executionStatus'] == 'partial'
    assert '과제 배치' in response.answer and '미완료' in response.answer
    assert '과제 Todo를 생성했습니다.' in response.answer
    assert 'actual-42' not in response.answer


def test_empty_satisfied_state_does_not_report_completed_without_evidence():
    response = result_response({'status': 'satisfied'}, 'thread-1')
    assert response.status == 'error'
    assert response.metadata['executionStatus'] == 'failed'


def test_mutation_result_is_visible_alongside_other_read_summary():
    response = result_response({'status': 'partial', 'summaries': ['조회한 공지 본문'],
        'results': [{'tool': 'todo_mutation', 'output': {
            'status': 'created', 'todo': {'id': 'actual-42', 'title': '과제'}}}],
        'error': '배치 실패'}, 'thread-1')
    assert '조회한 공지 본문' in response.answer
    assert '과제 Todo를 생성했습니다.' in response.answer
    assert 'actual-42' not in response.answer
    assert '작업을 완료하지 못했습니다.' in response.answer
    assert '배치 실패' not in response.answer


def test_failed_result_cannot_be_hidden_by_satisfied_flag():
    response = result_response({'status': 'satisfied', 'results': [{
        'tool': 'schedule_mutation', 'status': 'failed', 'error': '배치 실패', 'output': {},
    }]}, 'thread-1')
    assert response.status == 'error'
    assert response.metadata['executionStatus'] == 'failed'
    assert '일정 저장에 실패했습니다.' in response.answer
    assert '배치 실패' not in response.answer


def test_unknown_and_cancelled_responses_preserve_prior_saved_result():
    for state, public in [('unknown', 'error'), ('cancelled', 'cancelled')]:
        response = result_response({'status': state, 'results': [{
            'tool': 'todo_mutation', 'output': {'status': 'created', 'todo': {'id': 'saved-1', 'title': '과제'}},
        }]}, 'thread-1')
        assert response.status == public
        assert response.metadata['executionStatus'] == state
        assert '과제 Todo를 생성했습니다.' in response.answer
        assert 'saved-1' not in response.answer


@pytest.mark.parametrize('output', [
    {'status': 'failed', 'error': '백엔드 실패', 'todo': {'id': 'actual-42'}},
    {'status': 'unknown', 'error': '저장 여부 불명'},
    {'status': 'created', 'todo': {'title': '실제 ID가 없는 과제'}},
    {'todo': {'id': 'actual-42', 'title': '성공 결과 없음'}},
])
def test_mutation_without_verified_outcome_and_identity_is_not_completed(output):
    response = result_response({'status': 'satisfied', 'results': [
        {'tool': 'todo_mutation', 'output': output},
    ]}, 'thread-1')
    assert response.status == 'error'
    assert response.metadata['executionStatus'] in ('failed', 'unknown')
    if output.get('error'):
        assert 'Todo 저장에 실패했습니다.' in response.answer
        assert output['error'] not in response.answer


def test_public_answer_ignores_unknown_fields_and_raw_validation_errors():
    summary = visible_summary({
        'title': '공개 제목', 'text': '공개 본문',
        'internalSecret': 'SECRET_TOKEN', 'debugTrace': {'input_value': 'private'},
    })
    response = result_response({
        'status': 'failed',
        'error': '1 validation error input_value=72 https://errors.pydantic.dev/2.13/v/multiple_of',
        'summaries': [summary],
    }, 'thread-1')

    assert '공개 제목' in response.answer and '공개 본문' in response.answer
    for forbidden in ('SECRET_TOKEN', 'debugTrace', 'input_value', 'errors.pydantic.dev'):
        assert forbidden not in response.answer
    assert '작업을 완료하지 못했습니다.' in response.answer
