"""의미 행동을 레지스트리 검증된 호출로 변환한다. 자유 경로 binding은 없다."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from ..contracts import TOOL_CONTRACTS, validate_input_payload
from ..date_resolution import resolve_date_spec
from ..date_range import SEOUL
from ..models import DateSpec, ToolName, ToolOperation
from .execution import ExecutionStep
from .models import Action, Reference


KINDS = {
    'list_notices': ('academic_list', 'list'), 'search_notices': ('academic_search', 'search'),
    'read_notice': ('academic_detail', 'detail'), 'course_context': ('course_context', 'resolve'),
    'list_planner': ('planner_query', 'query'), 'summarize_deadlines': ('deadline_summary', 'summarize'),
    'analyze_schedule': ('schedule_analysis', 'analyze'), 'sync_status': ('sync_status', 'status'),
    'resolve_todo': ('todo_resolve', 'resolve'), 'create_todo': ('todo_mutation', 'create'),
    'update_todo': ('todo_mutation', 'update'), 'delete_todo': ('todo_mutation', 'delete'),
    'place_schedule': ('schedule_mutation', 'place'), 'move_schedule': ('schedule_mutation', 'move'),
    'resize_schedule': ('schedule_mutation', 'resize'), 'remove_schedule': ('schedule_mutation', 'remove'),
}


@dataclass
class Compilation:
    step: ExecutionStep | None = None
    missing: list[str] = field(default_factory=list)
    mutation: bool = False


def _provenance(entries: dict, ref: str):
    seen = set()
    while ref in entries and ref not in seen:
        seen.add(ref)
        yield ref
        ref = entries[ref]['source']
    yield ref


def _value(value, facts, *, kind=None, allowed_sources=None, allowed_refs=frozenset(),
           invalidated_refs=frozenset()):
    if isinstance(value, Reference):
        if facts is None:
            raise ValueError('reference store is missing')
        if allowed_sources is not None or invalidated_refs or (kind is not None and value.field is None):
            entries = facts.snapshot()
            entry = entries.get(value.ref)
        else:
            entries, entry = {}, None
        provenance = set(_provenance(entries, value.ref)) if entry else {value.ref}
        if provenance & invalidated_refs:
            raise ValueError('reference is invalidated')
        if entry and entry['kind'] == 'read_result':
            if allowed_sources is not None and entry['source'] not in allowed_sources:
                raise ValueError(f'no scoped {kind} evidence for this goal')
            candidates = [
                ref for ref, candidate in entries.items()
                if candidate['kind'] == kind and candidate['source'] == entry['source']
                and ref not in invalidated_refs
            ]
            if len(candidates) == 1:
                return facts.resolve(candidates[0], kind=kind)
            raise ValueError(f'one valid {kind} reference is required')
        if (allowed_sources is not None and value.ref not in allowed_refs
                and not provenance.intersection(allowed_sources)):
            raise ValueError('reference is outside this goal scope')
        return facts.resolve(value.ref, kind=kind, field=value.field)
    return value


def _date(value, facts, now, *, clock=False, deadline=False, resolver=None):
    value = resolver(value) if resolver else _value(value, facts)
    if isinstance(value, DateSpec):
        resolved = resolve_date_spec(value, now)
        value = resolved.get('start' if clock or (deadline and value.time) else 'date')
        if value is None:
            raise ValueError('a single date' + (' and time' if clock else '') + ' is required')
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('date must be a string or typed date specification')
    if clock:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if 'T' not in value or parsed.utcoffset() is None:
            raise ValueError('start requires date, time and timezone')
        value = parsed.astimezone(SEOUL).isoformat()
    elif len(value) == 10:
        date.fromisoformat(value)
    else:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.utcoffset() is None:
            raise ValueError('datetime requires timezone')
        if deadline:
            value = parsed.astimezone(SEOUL).isoformat()
    return value


def compile_action(action: Action, facts, *, now: datetime, action_id: str = 'action',
                   allowed_sources: set[str] | None = None,
                   allowed_refs: set[str] | None = None,
                   invalidated_refs: set[str] | None = None) -> Compilation:
    if action.kind not in KINDS:
        return Compilation()
    tool_name, operation = KINDS[action.kind]
    mutation = not TOOL_CONTRACTS[ToolName(tool_name)].read_only
    missing: list[str] = []
    args: dict[str, Any] = {}
    invalidated = invalidated_refs or set()
    scoped_refs = allowed_refs or set()

    def value(item, *, kind=None):
        return _value(item, facts, kind=kind, allowed_sources=allowed_sources,
                      allowed_refs=scoped_refs, invalidated_refs=invalidated)

    def put(name, value, *, required=False, slot=None):
        if value is not None and value != '':
            args[name] = value
        elif required:
            missing.append(slot or name)

    if hasattr(action, 'period'):
        period_required = action.kind not in {'list_notices', 'search_notices'}
        if action.period is None and period_required:
            missing.append('period')
        elif action.period is not None:
            period = resolve_date_spec(action.period, now)
            keys = ('dateFrom', 'dateTo') if action.kind in {'list_notices', 'search_notices'} else ('from', 'to')
            args.update({keys[0]: period['from'], keys[1]: period['to']})
    if action.kind in {'search_notices', 'resolve_todo'}:
        put('query', value(action.query), required=True)
    if action.kind == 'list_planner':
        put('todoQuery', value(action.query))
    if action.kind == 'read_notice':
        # Entity inputs identify the whole registered object. Structured output
        # models commonly retain a useful display field (for example
        # ``content``), but compiling that scalar would discard the notice ID.
        notice_ref = Reference(ref=action.notice.ref) if action.notice is not None else None
        notice = value(notice_ref, kind='notice')
        put('noticeId', notice.get('id') if isinstance(notice, dict) else None, required=True, slot='notice')
    if action.kind == 'course_context':
        put('courseName', value(action.course_name), required=True, slot='course_name')
    if action.kind == 'analyze_schedule':
        put('plannerData', value(action.planner, kind='planner'), required=True, slot='planner')
        args['minSlotMinutes'] = action.duration
    if action.kind in {'create_todo', 'update_todo'}:
        put('title', value(action.title), required=action.kind == 'create_todo')
        put('subject', value(action.subject))
        due = _date(action.due_date, facts, now, deadline=True, resolver=value)
        put('dueDate', due)
        if due is not None:
            # Bind precision before approval; Java otherwise defaults/preserves
            # allDay and may normalize a requested instant to Seoul midnight.
            args['allDay'] = len(due) == 10
        if action.kind == 'update_todo':
            put('completed', action.completed)
            if not args:
                missing.append('title')
    if hasattr(action, 'target'):
        # Target references identify a whole Todo. ``field=id`` is a common
        # structured-output shape, but resolving that scalar would discard the
        # verified object needed by the compiler and condition validator.
        target_ref = Reference(ref=action.target.ref) if action.target is not None else None
        target = value(target_ref, kind='todo')
        put('todoId' if tool_name == 'schedule_mutation' else 'itemId', target.get('id') if isinstance(target, dict) else None, required=True, slot='target')
    if action.kind in {'place_schedule', 'move_schedule'}:
        start = _date(action.start, facts, now, clock=True, resolver=value)
        day = _date(action.date, facts, now, resolver=value)
        if action.kind == 'move_schedule' and day and not start:
            put('date', day)
        else:
            put('start', start, required=True)
            put('duration', action.duration, required=True)
            if start:
                args['date'] = start[:10]
    if action.kind == 'resize_schedule':
        put('duration', action.duration, required=True)
    if missing:
        return Compilation(missing=missing, mutation=mutation)
    tool, op = ToolName(tool_name), ToolOperation(operation)
    validate_input_payload(tool, op, args)
    return Compilation(step=ExecutionStep(id=action_id, tool=tool, operation=op, args=args, requiresApproval=mutation), mutation=mutation)
