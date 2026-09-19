"""조회 결과를 실행 중 facts로 가져오는 v3 전용 어댑터."""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime

from ..backend_client import BackendError
from ..contracts import TOOL_CONTRACTS, validate_input_payload, validate_result_payload
from ..date_range import SEOUL
from ..tools import create_agent_tools
from ..todo_resolver import rank_todo_candidates
from .execution import ExecutionStep, tool_args
from .facts import FactStore, normalize_todo


def _objects(value, name):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError(f'{name} must be a collection of objects')
    return value


def _planner_data(output, args):
    data = deepcopy(output['plannerData'])
    scheduled = _objects(data.get('scheduled', output.get('scheduled', [])), 'scheduled')
    library = _objects(data.get('library', data.get('unplaced_todos',
        data.get('unplacedTodos', output.get('unplaced_todos', [])))), 'library')
    for key, items in (('scheduled', scheduled), ('library', library)):
        data[key] = []
        for item in items:
            if item.get('type') in ('TODO', 'PERSONAL_TODO', None):
                if key == 'library' and 'inLibrary' not in item:
                    item = {**item, 'inLibrary': True, 'raw': item.get('raw', item)}
                item = normalize_todo(item)
            data[key].append(deepcopy(item))
    for key in ('unplaced_todos', 'unplacedTodos'):
        if key in data:
            data[key] = deepcopy(data['library'])
    data.update({key: args[key] for key in ('from', 'to') if key in args})
    return data


def todo_items(raw):
    if isinstance(raw, dict):
        raw = raw.get('items')
    if not isinstance(raw, list) or any(not isinstance(item, dict) for item in raw):
        raise ValueError('invalid Todo collection')
    return raw


def _validate_raw(tool, raw):
    """Check wire collections before the legacy registry's default coercions."""
    if not isinstance(raw, dict):
        raise ValueError('read result must be an object')
    if tool in ('academic_list', 'academic_search'):
        keys = [key for key in ('candidates', 'notices') if key in raw]
        if not keys:
            raise ValueError('notice result has no collection')
        for key in keys:
            _objects(raw[key], key)
    elif tool == 'course_context':
        _objects(raw.get('notices'), 'notices')
    elif tool == 'planner_query':
        data = raw.get('plannerData', raw)
        keys = ('scheduled', 'library', 'unplaced_todos', 'unplacedTodos')
        if not isinstance(data, dict) or not any(key in data for key in keys):
            raise ValueError('planner result has no collection')
        for key in keys:
            if key in data:
                _objects(data[key], key)
    elif tool == 'sync_status':
        if 'noticeCount' not in raw:
            raise ValueError('sync result has no noticeCount')


def _filter_notice_period(raw, args):
    """Apply a closed date range to list results the backend cannot scope."""
    if not args.get('dateFrom') and not args.get('dateTo'):
        return raw
    def boundary(value, fallback):
        if not value:
            return fallback
        return datetime.fromisoformat(value.replace('Z', '+00:00')).date() if 'T' in value else date.fromisoformat(value)

    start = boundary(args.get('dateFrom'), date.min)
    end = boundary(args.get('dateTo'), date.max)

    def included(item):
        value = item.get('publishedAt')
        if not isinstance(value, str):
            raise ValueError('notice publishedAt must be an ISO date or datetime')
        try:
            if 'T' in value:
                published = datetime.fromisoformat(value.replace('Z', '+00:00'))
                if published.utcoffset() is None:
                    raise ValueError
                point = published.astimezone(SEOUL).date()
            else:
                point = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError('notice publishedAt must be an ISO date or timezone-aware datetime') from exc
        return start <= point <= end

    scoped = deepcopy(raw)
    for key in ('candidates', 'notices'):
        if key in scoped:
            scoped[key] = [item for item in scoped[key] if included(item)]
    return scoped


def _with_placement(items, planner):
    data = _planner_data({'plannerData': planner}, {})
    placements = {
        (item.get('type', 'PERSONAL_TODO'), item.get('id')): item
        for key in ('scheduled', 'library') for item in data[key]
        if item.get('id') is not None
    }
    merged = []
    for item in items:
        # Keep the original deadline and its provenance from /todos/all.
        value = normalize_todo(item)
        placement = placements.get((value['type'], value['id']))
        if placement is not None:
            value.update({key: placement[key] for key in (
                'scheduledDate', 'startsAt', 'endsAt', 'plannedStartAt', 'plannedEndAt', 'inLibrary',
            ) if key in placement})
            # Do not leave the old DTO's null planned fields able to erase a
            # joined fixture interval on the next normalization/restore.
            value.update(plannedStartAt=placement.get('startsAt'), plannedEndAt=placement.get('endsAt'))
        merged.append(value)
    return merged


async def execute_read(client, cookie, step):
    if not TOOL_CONTRACTS[step.tool].read_only:
        raise ValueError('execute_read only accepts read tools')
    if step.input_bindings or step.deferred_args:
        raise ValueError('read inputs must already be resolved')
    validate_input_payload(step.tool, step.operation, step.args)
    if step.tool.value == 'todo_resolve':
        # The legacy picker DTO omits deadline/source fields and inserts null
        # planned times. Rank with the existing search, then restore domain
        # facts from the exact authenticated source row, never from that DTO.
        items = [normalize_todo(item) for item in todo_items(await client.get_todo_candidates(cookie))
                 if item.get('type') not in ('IMPORTED_EVENT', 'imported_event')]
        args = step.args
        raw = rank_todo_candidates(items, args.get('query') or args.get('targetQuery'),
            title_hint=args.get('titleHint'), subject_hint=args.get('subjectHint'),
            date_hint=args.get('dateHint'), folder_hint=args.get('folderHint'),
            item_id=args.get('itemId'), top_k=args.get('topK', 20))
        by_id = {str(item['id']): item for item in items}
        def hydrate(candidate):
            item = by_id[str(candidate['id'])]
            merged = {**candidate, **item}
            for key in ('plannedStartAt', 'plannedEndAt'):
                if key not in item:
                    merged.pop(key, None)
            merged['location'] = '보관함' if item.get('inLibrary') else '시간표'
            return merged
        raw['candidates'] = [hydrate(candidate) for candidate in raw['candidates']]
        if raw.get('selectedTodo') is not None:
            raw['selectedTodo'] = hydrate(raw['selectedTodo'])
        return validate_result_payload(step.tool, step.operation, raw)
    if step.tool.value == 'deadline_summary':
        from .facts import deadline_summary
        items = todo_items(await client.get_todo_candidates(cookie))
        if step.args.get('plannerData') is not None:
            items = _with_placement(items, step.args['plannerData'])
        items = [normalize_todo(item) for item in items if item.get('type') != 'IMPORTED_EVENT']
        if step.args.get('includeCompleted') is False:
            items = [item for item in items if not item.get('completed')]
        return {'deadlines': deadline_summary(items, from_date=step.args.get('from'), to_date=step.args.get('to')),
                **{key: step.args[key] for key in ('from', 'to') if key in step.args}}
    tool = getattr(create_agent_tools(client, cookie), step.tool.value)
    try:
        raw = await tool.ainvoke(tool_args(step))
    except BackendError as exc:
        raise ValueError(f'{exc.code}: {exc}') from exc
    _validate_raw(step.tool.value, raw)
    if step.tool.value in {'academic_list', 'academic_search'}:
        raw = _filter_notice_period(raw, step.args)
    output = validate_result_payload(step.tool, step.operation, raw)
    if step.tool.value == 'planner_query':
        data = _planner_data(output, step.args)
        output['plannerData'] = data
        output['scheduled'] = deepcopy(data['scheduled'])
        output['unplaced_todos'] = deepcopy(data['library'])
    if step.tool.value == 'schedule_analysis':
        output.update({key: step.args[key] for key in ('from', 'to') if key in step.args})
    return output


def ingest_result(store, tool, output, source):
    """Preserve the complete read plus typed objects, including empty evidence.

    Validate the whole batch before touching the caller's store. A malformed
    result is a contract error, never an empty successful lookup.
    """
    if not isinstance(output, dict):
        raise ValueError('read output must be an object')
    facts = []
    if tool in ('academic_list', 'academic_search'):
        facts.extend(('notice', item) for item in _objects(output.get('candidates'), 'candidates'))
    elif tool == 'course_context':
        if output.get('course') is not None and not isinstance(output['course'], dict):
            raise ValueError('course must be an object')
        facts.extend(('notice', item) for item in _objects(output.get('notices'), 'notices'))
    elif tool == 'academic_detail':
        facts.append(('notice', output.get('notice')))
    elif tool == 'todo_resolve':
        facts.extend(('todo', item) for item in _objects(output.get('candidates'), 'candidates'))
    elif tool == 'planner_query':
        data = output.get('plannerData')
        if not isinstance(data, dict):
            raise ValueError('plannerData must be an object')
        facts.append(('planner', data))
        for key in ('scheduled', 'library'):
            for todo in _objects(data.get(key, []), key):
                if todo.get('type') in ('TODO', 'PERSONAL_TODO', None):
                    facts.append(('todo', todo))
    elif tool == 'schedule_analysis':
        _objects(output.get('conflicts'), 'conflicts')
        slots = _objects(output.get('free_slots'), 'free_slots')
        facts.append(('slots', slots))
        facts.extend(('slot', slot) for slot in slots)
    elif tool == 'deadline_summary':
        deadlines = _objects(output.get('deadlines'), 'deadlines')
        facts.append(('deadlines', deadlines))
        facts.extend(('todo', item) for item in deadlines)
    elif tool == 'sync_status':
        count = output.get('noticeCount')
        if type(count) is not int or count < 0:
            raise ValueError('noticeCount must be a nonnegative integer')
    else:
        raise ValueError(f'unsupported read tool: {tool}')
    # Full collections, course metadata, collisions, and source dates must be
    # referenceable even when no individual candidate exists.
    facts.append(('read_result', {'tool': tool, **output}))
    staged = FactStore(store.run_id)
    for kind, value in facts:
        staged.add(kind, value, source)
    return [store.add(entry['kind'], entry['value'], source) for entry in staged.snapshot().values()]
