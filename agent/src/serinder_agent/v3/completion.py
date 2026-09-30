"""검증된 자료만 사용자에게 표시한다. 모델의 성공 선언은 사용하지 않는다."""
from __future__ import annotations

from datetime import datetime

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
_MUTATION_GOAL_KINDS = {'create', 'update', 'delete', 'place', 'move', 'resize', 'remove'}
_PUBLIC_SUMMARY_FIELDS = {
    'title', 'content', 'body', 'text', 'summary', 'dueAt', 'dueDate', 'deadline',
    'scheduledDate', 'startsAt', 'endsAt', 'plannedStartAt', 'plannedEndAt',
    'originalStartsAt', 'publishedAt', 'sourceUrl', 'courseName', 'course', 'name',
    'completed', 'candidates', 'notices', 'notice', 'todo', 'schedule', 'plannerData',
    'scheduled', 'library', 'unplaced_todos', 'deadlines', 'conflicts', 'items',
    'free_slots', 'freeSlots', 'from', 'to', 'fromDate', 'toDate', 'lastSyncedAt',
    'noticeCount', 'status', 'start', 'end', 'date',
}


def _result_error(result):
    output = result.get('output') or {}
    error = result.get('error') or output.get('error')
    if error:
        if result.get('tool') == 'schedule_mutation':
            return '일정 저장에 실패했습니다.'
        if result.get('tool') == 'todo_mutation':
            return 'Todo 저장에 실패했습니다.'
        return '작업 처리 중 오류가 발생했습니다.'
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


def _public_run_error(error):
    if not isinstance(error, str) or not error.strip():
        return None
    safe_prefixes = (
        '요청을 안전하게 해석하지 못했습니다.',
        '필요한 입력을 확인하지 못했습니다.',
        '저장 작업 검증 중 오류가 발생해 중단했습니다.',
        '실행 상한에 도달했습니다.',
        '지원하지 않는 작업:',
    )
    if error.startswith(safe_prefixes):
        return error
    return '작업을 완료하지 못했습니다.'


def visible_summary(value):
    if isinstance(value, list):
        return '\n'.join(visible_summary(item) for item in value) or '해당 항목이 없습니다.'
    if isinstance(value, dict):
        parts = [str(value['title'])] if value.get('title') else []
        for key, item in value.items():
            if key == 'title' or key not in _PUBLIC_SUMMARY_FIELDS:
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


def _time_range(todo):
    start, end = todo.get('startsAt'), todo.get('endsAt')
    if not isinstance(start, str):
        return None
    try:
        start_at = datetime.fromisoformat(start.replace('Z', '+00:00'))
        end_at = datetime.fromisoformat(end.replace('Z', '+00:00')) if isinstance(end, str) else None
    except ValueError:
        return None
    value = start_at.strftime('%Y-%m-%d %H:%M')
    if end_at is None:
        return value
    end_value = end_at.strftime('%Y-%m-%d %H:%M' if end_at.date() != start_at.date() else '%H:%M')
    return value + '–' + end_value


def _mutation_summaries(results):
    mutations = []
    for result in results:
        if result.get('tool') not in _MUTATION_OUTCOMES or _result_error(result):
            continue
        output = result.get('output') or {}
        todo = output.get('todo') or output.get('schedule') or {}
        mutations.append((output.get('status'), todo))
    scheduled_ids = {
        str(todo.get('id')) for status, todo in mutations
        if status in {'placed', 'moved', 'resized'} and todo.get('id') is not None
    }
    messages = []
    for status, todo in mutations:
        if status == 'created' and str(todo.get('id')) in scheduled_ids:
            continue
        title = todo.get('title') or 'Todo'
        if status == 'created':
            due = todo.get('dueAt')
            messages.append(f'{title} Todo를 생성했습니다.' + (f' 마감: {due}' if due else ''))
        elif status == 'updated':
            messages.append(f'{title} Todo를 수정했습니다.')
        elif status == 'deleted':
            messages.append(f'{title} Todo를 삭제했습니다.')
        elif status in {'placed', 'moved', 'resized'}:
            when = _time_range(todo)
            verb = {'placed': '등록', 'moved': '이동', 'resized': '변경'}[status]
            messages.append(f'{title} 일정을' + (f' {when}에' if when else '') + f' {verb}했습니다.')
        elif status == 'removed':
            messages.append(f'{title} 일정 배치를 해제했습니다.')
    return messages


def _read_summary(result):
    output = result.get('output') or {}
    tool = result.get('tool')
    if tool in {'academic_list', 'academic_search'}:
        notices = output.get('candidates', output.get('notices', []))
        return f'공지 {len(notices)}건을 찾았습니다.' if isinstance(notices, list) else '공지를 조회했습니다.'
    if tool == 'course_context':
        notices = output.get('notices', [])
        return f'과목 공지 {len(notices)}건을 찾았습니다.' if isinstance(notices, list) else '과목 정보를 조회했습니다.'
    if tool == 'academic_detail':
        return visible_summary(output.get('notice', {}))
    if tool == 'todo_resolve':
        candidates = output.get('candidates', [])
        return f'Todo {len(candidates)}개를 찾았습니다.' if isinstance(candidates, list) else 'Todo를 조회했습니다.'
    if tool == 'planner_query':
        planner = output.get('plannerData', {})
        scheduled = planner.get('scheduled', []) if isinstance(planner, dict) else []
        library = planner.get('library', []) if isinstance(planner, dict) else []
        if isinstance(scheduled, list) and isinstance(library, list):
            return f'시간표 일정 {len(scheduled)}개와 미배치 Todo {len(library)}개를 확인했습니다.'
        return '시간표를 조회했습니다.'
    if tool == 'deadline_summary':
        deadlines = output.get('deadlines', [])
        return f'마감 일정 {len(deadlines)}개를 확인했습니다.' if isinstance(deadlines, list) else '마감 일정을 조회했습니다.'
    if tool == 'schedule_analysis':
        conflicts, slots = output.get('conflicts', []), output.get('free_slots', [])
        if isinstance(conflicts, list) and isinstance(slots, list):
            return f'일정 충돌 {len(conflicts)}개와 빈 시간 {len(slots)}개를 확인했습니다.'
        return '일정을 분석했습니다.'
    if tool == 'sync_status':
        count = output.get('noticeCount')
        return f'공지 {count}개의 동기화 상태를 확인했습니다.' if isinstance(count, int) else '동기화 상태를 확인했습니다.'
    return '조회 결과를 확인했습니다.'


def _is_internal_mutation_lookup(result, goal_kinds):
    return (result.get('tool') == 'todo_resolve'
            and goal_kinds.get(result.get('goalId')) in _MUTATION_GOAL_KINDS)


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
    summaries = [summary for summary in run.get('summaries', []) if not summary.startswith('저장 확인: ')]
    show_reads = not summaries
    goal_kinds = {goal.get('id'): goal.get('kind') for goal in goals}
    for result, error in zip(results, errors):
        if ('output' in result and result['output'] and show_reads
                and result.get('tool') not in ('todo_mutation', 'schedule_mutation')
                and not _is_internal_mutation_lookup(result, goal_kinds)):
            output = result['output']
            summary = _read_summary(result)
            if not any(summary in existing for existing in summaries):
                summaries.append(summary)
        if error:
            summaries.append(error)
    summaries.extend(summary for summary in _mutation_summaries(results) if summary not in summaries)
    for goal in unsupported:
        summaries.append('지원하지 않는 요청: ' + goal.get('description', '지원 불가'))
    if state not in ('satisfied', 'cancelled'):
        for goal in unfinished:
            summaries.append('미완료: ' + goal.get('description', goal.get('id', '작업')))
    if public_error := _public_run_error(run.get('error')):
        summaries.append(public_error)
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
