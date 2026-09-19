"""검증된 자료만 사용자에게 표시한다. 모델의 성공 선언은 사용하지 않는다."""
from __future__ import annotations

from ..models import AgentIntent, AgentResponse


_LABELS = {
    'id': 'ID', 'type': '유형', 'content': '본문', 'body': '본문', 'text': '본문', 'summary': '요약',
    'dueAt': '마감', 'dueDate': '마감', 'deadline': '마감', 'scheduledDate': '배치일',
    'startsAt': '배치 시작', 'endsAt': '배치 종료', 'plannedStartAt': '배치 시작', 'plannedEndAt': '배치 종료',
    'originalStartsAt': '원본 날짜', 'publishedAt': '게시일', 'sourceUrl': '출처',
    'courseName': '과목', 'course': '과목', 'name': '이름', 'completed': '완료 여부',
    'candidates': '조회 항목', 'notices': '공지', 'notice': '공지', 'todo': 'Todo', 'schedule': '일정',
    'plannerData': '시간표', 'scheduled': '배치된 일정', 'library': '미배치 Todo',
    'unplaced_todos': '미배치 Todo', 'deadlines': '마감 목록', 'conflicts': '충돌', 'items': '항목',
    'free_slots': '빈 시간', 'freeSlots': '빈 시간', 'from': '조회 시작', 'to': '조회 종료',
    'fromDate': '조회 시작', 'toDate': '조회 종료', 'lastSyncedAt': '마지막 동기화', 'noticeCount': '공지 수',
    'status': '결과', 'deletedTodoId': '삭제된 ID', 'start': '시작', 'end': '종료', 'date': '날짜',
}
_OUTCOMES = {
    'created': '생성됨', 'updated': '수정됨', 'deleted': '삭제됨', 'placed': '배치됨',
    'moved': '이동됨', 'resized': '시간 변경됨', 'removed': '배치 해제됨',
    'failed': '실패', 'unknown': '확인 불가', 'unsupported': '지원 불가',
}
_MUTATION_OUTCOMES = {
    'todo_mutation': {'created', 'updated', 'deleted'},
    'schedule_mutation': {'placed', 'moved', 'resized', 'removed'},
}


def _result_error(result):
    output = result.get('output') or {}
    error = result.get('error') or output.get('error')
    if error:
        return str(error)
    if result.get('status') in ('failed', 'partial', 'unknown', 'unsupported'):
        return '작업 결과: ' + _OUTCOMES.get(result['status'], result['status'])
    outcomes = _MUTATION_OUTCOMES.get(result.get('tool'))
    if outcomes is not None:
        if output.get('status') not in outcomes:
            return '저장 결과를 확인하지 못했습니다.'
        target = output.get('todo') or output.get('schedule') or {}
        identifier = output.get('deletedTodoId') if output['status'] == 'deleted' else None
        identifier = identifier if identifier is not None else target.get('id')
        if isinstance(identifier, bool) or not isinstance(identifier, (str, int)) or not str(identifier).strip():
            return '저장된 대상의 실제 ID를 확인하지 못했습니다.'
    return None


def visible_summary(value):
    if isinstance(value, list):
        return '\n'.join(visible_summary(item) for item in value) or '해당 항목이 없습니다.'
    if isinstance(value, dict):
        parts = [str(value['title'])] if value.get('title') else []
        for key, item in value.items():
            if key in ('raw', 'title', 'tool') or '.' in key:
                continue
            if key in ('plannedStartAt', 'plannedEndAt') and item == value.get(
                'startsAt' if key == 'plannedStartAt' else 'endsAt'
            ):
                continue
            if key == 'status' and isinstance(item, str):
                item = _OUTCOMES.get(item, item)
            parts.append(f'{_LABELS.get(key, key)}: {visible_summary(item)}')
        return '\n'.join(parts) or '해당 항목이 없습니다.'
    if value is None:
        return '미확인'
    if isinstance(value, bool):
        return '예' if value else '아니오'
    return str(value)


def result_response(run, thread_id):
    state = run.get('status', 'failed')
    goals = run.get('goals', [])
    results = run.get('results', [])
    unsupported = [goal for goal in goals if goal.get('kind') == 'unsupported']
    unfinished = [goal for goal in goals if goal.get('kind') != 'unsupported' and goal.get('id') not in run.get('done', [])]
    errors = [_result_error(result) for result in results]
    failures = [result for result, error in zip(results, errors) if error]
    progress = bool(run.get('done')) or any(result not in failures and result.get('output') for result in results)
    if state == 'satisfied':
        if run.get('error') or failures:
            state = 'partial' if progress else 'failed'
            if any(result.get('status') == 'unknown' or result.get('output', {}).get('status') == 'unknown'
                   for result in failures):
                state = 'unknown'
        elif unsupported:
            state = 'partial' if any(goal.get('id') in run.get('done', [])
                for goal in goals if goal.get('kind') != 'unsupported') else 'unsupported'
        elif unfinished:
            state = 'partial' if progress else 'failed'
        elif not results and not run.get('summaries'):
            state = 'failed'
    status = {'satisfied': 'completed', 'partial': 'error', 'failed': 'error', 'unknown': 'error', 'cancelled': 'cancelled'}.get(state, 'error')
    summaries = list(run.get('summaries', []))
    show_reads = not summaries
    for result, error in zip(results, errors):
        if 'output' in result and result['output'] and (show_reads or result.get('tool') in ('todo_mutation', 'schedule_mutation')):
            output = result['output']
            if error and output.get('status') in _MUTATION_OUTCOMES.get(result.get('tool'), set()):
                output = {**output, 'status': 'unknown'}
            summary = visible_summary(output)
            if not any(summary in existing for existing in summaries):
                summaries.append(summary)
        if error:
            summaries.append(error)
    for goal in unsupported:
        summaries.append('지원하지 않는 요청: ' + goal.get('description', '지원 불가'))
    if state not in ('satisfied', 'cancelled'):
        for goal in unfinished:
            summaries.append('미완료: ' + goal.get('description', goal.get('id', '작업')))
    if run.get('error'):
        summaries.append(run['error'])
    if state == 'partial':
        summaries.insert(0, '일부 작업만 완료했습니다. 이미 저장한 작업은 반복하지 않습니다.')
    elif state == 'unknown':
        summaries.insert(0, '저장 여부를 확인하지 못해 추가 실행을 중단했습니다.')
    elif state == 'cancelled':
        summaries.append('요청한 변경을 취소했습니다.')
    return AgentResponse(intent=AgentIntent.COMPOSITE_READ, answer='\n\n'.join(summaries) or '요청을 완료하지 못했습니다.',
        status=status, threadId=thread_id, data={'results': run.get('results', [])},
        metadata={'graphVersion': 'v3', 'executionStatus': state, 'runId': run.get('id'),
            'goals': run.get('goals', []), 'events': run.get('events', []), 'stepResults': run.get('outputs', {}),
            'facts': run.get('facts', {}), 'llmCalls': run.get('llm_calls', 0)})
