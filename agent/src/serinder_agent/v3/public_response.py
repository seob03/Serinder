"""Project internal graph responses onto the browser/persisted public contract."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from ..models import AgentResponse
from .selection import project_candidate


_MUTATION_GOAL_KINDS = {'create', 'update', 'delete', 'place', 'move', 'resize', 'remove'}
_METADATA_FIELDS = {
    'graphVersion', 'executionStatus', 'interruptId', 'pendingKind', 'missingFields',
    'inputSchema', 'selectionType', 'candidates', 'allowRequery', 'inputRejected', 'actions',
    'comparisonId',
}
_ACTION_ARG_FIELDS = {
    'title', 'dueDate', 'subject', 'completed', 'important', 'allDay',
    'start', 'duration', 'date',
}
_ITEM_FIELDS = {
    'type', 'title', 'startsAt', 'endsAt', 'scheduledDate', 'allDay', 'completed',
    'courseName', 'inLibrary', 'dueAt', 'duePrecision', 'deadlineKnown',
}
_NOTICE_FIELDS = {
    'title', 'courseName', 'body', 'content', 'text', 'summary', 'author',
    'publishedAt', 'sourceUrl',
}


class _PublicIds:
    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    def item(self, value: Any) -> str:
        key = str(value) if value is not None else f'missing:{len(self._values)}'
        if key not in self._values:
            self._values[key] = f'item-{len(self._values) + 1}'
        return self._values[key]


def _public_item(value: Any, ids: _PublicIds) -> dict[str, Any] | None:
    if not isinstance(value, dict) or not isinstance(value.get('title'), str):
        return None
    result = {key: deepcopy(item) for key, item in value.items() if key in _ITEM_FIELDS}
    result['id'] = ids.item(value.get('id'))
    result['title'] = value['title']
    if 'courseName' not in result and value.get('subject') is not None:
        result['courseName'] = value['subject']
    return result


def _public_notice(value: Any, index: int) -> dict[str, Any] | None:
    if not isinstance(value, dict) or not isinstance(value.get('title'), str):
        return None
    result = {key: deepcopy(item) for key, item in value.items() if key in _NOTICE_FIELDS}
    result['id'] = f'notice-{index}'
    result['courseId'] = f'course-{index}'
    result['title'] = value['title']
    if 'body' not in result:
        result['body'] = value.get('content') or value.get('text') or value.get('summary') or ''
    return result


def _public_items(values: Any, ids: _PublicIds) -> list[dict[str, Any]]:
    if not isinstance(values, list):
        return []
    return [item for value in values if (item := _public_item(value, ids)) is not None]


def _public_notices(values: Any) -> list[dict[str, Any]]:
    if not isinstance(values, list):
        return []
    return [item for index, value in enumerate(values, 1)
            if (item := _public_notice(value, index)) is not None]


def _public_output(tool: str, output: Any, ids: _PublicIds) -> dict[str, Any]:
    if not isinstance(output, dict):
        return {}
    if tool in {'academic_list', 'academic_search'}:
        return {'candidates': _public_notices(output.get('candidates', output.get('notices')))}
    if tool == 'academic_detail':
        notice = _public_notice(output.get('notice'), 1)
        return {'notice': notice} if notice else {}
    if tool == 'course_context':
        return {'notices': _public_notices(output.get('notices'))}
    if tool == 'todo_resolve':
        candidates = output.get('candidates')
        if not isinstance(candidates, list):
            return {'candidates': []}
        projected = []
        for index, value in enumerate(candidates, 1):
            if isinstance(value, dict):
                candidate = project_candidate(value, index)
                candidate['id'] = ids.item(value.get('id'))
                candidate['type'] = value.get('type', 'PERSONAL_TODO')
                projected.append(candidate)
        return {'candidates': projected}
    if tool == 'planner_query':
        planner = output.get('plannerData')
        if not isinstance(planner, dict):
            return {}
        return {'plannerData': {
            'scheduled': _public_items(planner.get('scheduled'), ids),
            'library': _public_items(planner.get('library'), ids),
            'from': planner.get('from') or '',
            'to': planner.get('to') or '',
        }}
    if tool == 'deadline_summary':
        return {'deadlines': _public_items(output.get('deadlines'), ids)}
    if tool == 'schedule_analysis':
        conflicts = []
        for conflict in output.get('conflicts', []) if isinstance(output.get('conflicts'), list) else []:
            if not isinstance(conflict, dict):
                continue
            labels = []
            for item in conflict.get('items', []) if isinstance(conflict.get('items'), list) else []:
                labels.append(item.get('title', '일정') if isinstance(item, dict) else '일정')
            conflicts.append({'date': conflict.get('date'), 'items': labels})
        slots = []
        for slot in output.get('free_slots', []) if isinstance(output.get('free_slots'), list) else []:
            if isinstance(slot, dict):
                slots.append({key: slot.get(key) for key in ('start', 'end', 'date') if slot.get(key) is not None})
        return {'conflicts': conflicts, 'free_slots': slots}
    if tool == 'sync_status':
        return {key: output.get(key) for key in ('noticeCount', 'lastSyncedAt') if key in output}
    if tool in {'todo_mutation', 'schedule_mutation'}:
        item = _public_item(output.get('todo') or output.get('schedule'), ids)
        result = {'status': output.get('status')}
        if item:
            result['todo'] = item
        return result
    return {}


def _public_results(response: AgentResponse, ids: _PublicIds) -> list[dict[str, Any]]:
    data = response.data if isinstance(response.data, dict) else {}
    results = data.get('results') if isinstance(data.get('results'), list) else []
    goals = response.metadata.get('goals') if isinstance(response.metadata.get('goals'), list) else []
    goal_kinds = {goal.get('id'): goal.get('kind') for goal in goals if isinstance(goal, dict)}
    projected = []
    for result in results:
        if not isinstance(result, dict) or not isinstance(result.get('tool'), str):
            continue
        if (result['tool'] == 'todo_resolve'
                and goal_kinds.get(result.get('goalId')) in _MUTATION_GOAL_KINDS):
            continue
        public = {
            'goalId': result.get('goalId'),
            'tool': result['tool'],
            'output': _public_output(result['tool'], result.get('output'), ids),
        }
        if result.get('status') is not None:
            public['status'] = result['status']
        projected.append(public)
    return projected


def _public_action(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    result = {key: deepcopy(value[key]) for key in (
        'tool', 'operation', 'goalId', 'targetFromGoal', 'durationSource'
    ) if key in value}
    args = value.get('args')
    result['args'] = ({key: deepcopy(item) for key, item in args.items() if key in _ACTION_ARG_FIELDS}
                      if isinstance(args, dict) else {})
    return result


def project_public_response(response: AgentResponse) -> AgentResponse:
    """Remove trace/private backend data before HTTP output and chat persistence."""
    ids = _PublicIds()
    metadata = {key: deepcopy(value) for key, value in response.metadata.items()
                if key in _METADATA_FIELDS}
    if isinstance(metadata.get('candidates'), list):
        metadata['candidates'] = [
            {key: deepcopy(item) for key, item in candidate.items()
             if key in {'choice', 'title', 'courseName', 'scheduledDate', 'startsAt', 'endsAt',
                        'completed', 'inLibrary', 'location', 'publishedAt'}}
            for candidate in metadata['candidates'] if isinstance(candidate, dict)
        ]
    if isinstance(metadata.get('actions'), list):
        metadata['actions'] = [item for value in metadata['actions']
                               if (item := _public_action(value)) is not None]
    payload = response.model_dump(by_alias=True, mode='python')
    payload['metadata'] = metadata
    payload['data'] = {'results': _public_results(response, ids)} if isinstance(response.data, dict) else None
    return AgentResponse.model_validate(payload)


__all__ = ['project_public_response']
