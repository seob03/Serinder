"""v3: 단일 작성자 상태, typed 제안, interrupt 귀속, 검증된 쓰기.

LangGraph 체크포인트에는 직렬화 가능한 run 하나만 기록한다. resume는
Command(resume=...)로만 전달하며 같은 채널을 update와 노드에서 중복 갱신하지 않는다.
"""
from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
from typing import Any, TypedDict
import uuid
from weakref import WeakValueDictionary

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt

from .chat_store import owner_key_from_cookie
from .date_range import SEOUL
from .models import AgentIntent, AgentResponse
from .v3.compiler import compile_action, KINDS
from .v3.completion import result_response, visible_summary
from .v3.executor import execute_read, ingest_result
from .v3.facts import FactStore
from .v3.journal import MutationJournal, payload_fingerprint
from .v3.hitl import interpret_reply
from .v3.input_values import (
    InputValueError, normalize_fields, public_input_feedback, validate_schedule_grid,
)
from .v3.models import Goal, GoalPlan, parse_action, ready_goals
from .v3.selection import project_candidate, reusable_confirmation
from .v3.progression import verified_read_evidence
from .v3.goal_outcomes import (
    comparison_summary, no_change_summary, record_read_proof, validate_mutation_condition,
)

DEFAULT_CHECKPOINTER = MemorySaver()
DEFAULT_JOURNAL = MutationJournal(':memory:')
_LOCKS: WeakValueDictionary = WeakValueDictionary()
MUTATION_GOALS = {kind: operation for kind, (tool, operation) in KINDS.items()
    if tool in ('todo_mutation', 'schedule_mutation')}
FIELD_LABELS = {'title': '제목', 'due_date': '마감일', 'subject': '과목', 'course_name': '과목명',
    'start': '시작 시각', 'date': '날짜', 'duration': '소요 시간(분)', 'period': '조회 기간', 'query': '검색어'}
OPERATION_LABELS = {'create': 'Todo 생성', 'update': 'Todo 정보 수정', 'delete': 'Todo 원본 삭제',
    'place': '일정 배치', 'move': '일정 이동', 'resize': '일정 시간 변경', 'remove': '일정 배치 해제 (Todo 유지)'}


class GraphV3State(TypedDict):
    run: dict[str, Any]


def _event(run, kind, **values):
    run['events'].append({'seq': len(run['events']) + 1, 'type': kind, **values})


def _stop(run, message, status='failed'):
    run['status'] = 'partial' if run.get('done') and status == 'failed' else status
    run['error'] = message
    run['pending'] = None


def _pending(run, kind, *, fields=None, candidates=None, before=None, payload=None, batch=None,
             prefetch=None, schedule_goal_id=None):
    run['pending'] = {'id': uuid.uuid4().hex, 'runId': run['id'], 'actionId': run['action_id'],
        'kind': kind, 'fields': fields or [], 'candidates': candidates or [], 'before': before,
        'payload': payload, 'batch': batch or [], 'prefetch': prefetch,
        'scheduleGoalId': schedule_goal_id}
    _event(run, 'awaiting_approval' if kind == 'approval' else 'needs_input', interruptId=run['pending']['id'], pendingKind=kind)


def _goal(run, identifier):
    for goal in run['goals']:
        if goal['id'] == identifier:
            return goal
    raise ValueError('unknown goal')


def _new_run(question, now, history):
    return {'id': uuid.uuid4().hex, 'question': question, 'now': now.isoformat(), 'history': history or [],
        'goals': [], 'facts': {}, 'results': [], 'outputs': {}, 'summaries': [], 'done': [], 'events': [],
        'status': 'running', 'pending': None, 'action': None, 'action_id': None,
        'llm_calls': 0, 'steps': 0, 'repair_count': 0, 'no_progress': 0, 'seen': [], 'selection': {},
        'confirmed_fields': {}, 'confirmed_selections': {}, 'selected_facts': {}, 'candidates': {},
        'invalidated_refs': [], 'failed_goals': {}, 'target_reselection': {}}


def _block_dependents(run):
    for _ in run['goals']:
        for goal in run['goals']:
            if goal['id'] not in run['done'] and any(dep in run['failed_goals'] for dep in goal.get('depends_on', [])):
                run['failed_goals'][goal['id']] = '선행 작업이 완료되지 않았습니다.'


def _choose(run, store, goal_id, ref, *, confirmed=False):
    kind = store.snapshot()[ref]['kind']
    if kind == 'todo' and run.get('target_reselection', {}).get(goal_id):
        candidates = run['candidates'].get(goal_id, [])
        if ref not in candidates or (len(candidates) > 1 and not confirmed):
            raise ValueError('target reselection requires a fresh scoped lookup and user choice')
    confirmations = run.setdefault('confirmed_selections', {}).setdefault(goal_id, {})
    if kind in confirmations and confirmations[kind] != ref:
        raise ValueError('confirmed choice cannot be replaced without an explicit user change')
    if confirmed:
        confirmations[kind] = ref
    run['selected_facts'].setdefault(goal_id, {})[kind] = ref
    if kind == 'todo':
        run['selection'][goal_id] = ref
        run.get('target_reselection', {}).pop(goal_id, None)
    _event(run, 'selected', goalId=goal_id, ref=ref, confirmed=confirmed)


def _clear_choices(run, goal_id):
    for name in ('selection', 'selected_facts', 'candidates', 'confirmed_selections', 'target_reselection'):
        run.get(name, {}).pop(goal_id, None)


def _propagate_verified_todo(run, store, source_goal_id, todo_ref):
    value = store.resolve(todo_ref, kind='todo')
    for dependent in run['goals']:
        if (source_goal_id not in dependent.get('depends_on', [])
                or dependent['kind'] not in {'update', 'delete', 'place', 'move', 'resize', 'remove'}):
            continue
        goal_id = dependent['id']
        current = run.get('selected_facts', {}).get(goal_id, {}).get('todo')
        if current is None:
            _choose(run, store, goal_id, todo_ref, confirmed=True)
            continue
        current_value = store.resolve(current, kind='todo')
        if (current_value.get('id'), current_value.get('type')) != (value.get('id'), value.get('type')):
            continue
        run['selected_facts'][goal_id]['todo'] = todo_ref
        run['selection'][goal_id] = todo_ref
        confirmed = run.get('confirmed_selections', {}).get(goal_id, {})
        if confirmed.get('todo') == current:
            confirmed['todo'] = todo_ref
        _event(run, 'selection_refreshed', goalId=goal_id, previousRef=current,
               ref=todo_ref, targetId=value.get('id'))


def _complete_verified_reads(run):
    """Advance only read goals whose immutable typed requirement is proven."""
    for goal in run.get('goals', []):
        evidence = verified_read_evidence(run, goal['id'])
        if evidence is None:
            continue
        run['done'].append(goal['id'])
        _event(run, 'goal_satisfied', goalId=goal['id'], outcome='verified_read', evidence=evidence)


def _dependency_ids(run, goal_id, *, include_self=False):
    dependencies, pending = set(), [goal_id] if include_self else list(_goal(run, goal_id).get('depends_on', []))
    while pending:
        identifier = pending.pop()
        if identifier in dependencies:
            continue
        dependencies.add(identifier)
        pending.extend(_goal(run, identifier).get('depends_on', []))
    return dependencies


def _complete_ranked_selection(run, store, goal_id, ref):
    """Complete a model-created selection read from dependency-owned evidence.

    Goal generation occasionally represents "pick the most urgent item from the
    previous list" as a read goal. The select action is deterministic, so accept
    it only when the chosen typed fact came from a declared read dependency and
    the completion requires no additional fact kind.
    """
    goal = Goal.model_validate(_goal(run, goal_id))
    completion = goal.completion
    if goal.kind == 'compare':
        entry = store.snapshot().get(ref)
        if not entry:
            return False
        dependencies = _dependency_ids(run, goal_id)
        if not any(
            proof.get('goal_id') in dependencies
            and (ref in proof.get('refs', []) or entry.get('source') == proof.get('action_id'))
            for proof in run.get('read_proofs', {}).values()
        ):
            return False
        dependents = [item for item in run['goals'] if goal_id in item.get('depends_on', [])]
        bridge = next((item for item in dependents
                       if ((item.get('kind') == 'read'
                            and (item.get('completion') or {}).get('evidence') == 'notice_detail')
                           or item.get('kind') == 'create')
                       and entry['kind'] == 'notice'), None)
        if bridge is None:
            return False
        run['done'].append(goal_id)
        _event(run, 'goal_satisfied', goalId=goal_id, outcome='selected_candidate', evidence=[ref])
        _choose(run, store, bridge['id'], ref, confirmed=True)
        return True
    if goal.kind != 'read' or completion is None or completion.evidence not in {'todos', 'notices'}:
        return False
    expected_kind = 'todo' if completion.evidence == 'todos' else 'notice'
    if set(completion.required) - {expected_kind}:
        return False
    entry = store.snapshot().get(ref)
    if not entry or entry['kind'] != expected_kind:
        return False
    dependencies = _dependency_ids(run, goal_id)
    proved = any(
        proof.get('goal_id') in dependencies
        and (ref in proof.get('refs', []) or entry.get('source') == proof.get('action_id'))
        for proof in run.get('read_proofs', {}).values()
    )
    if not proved:
        return False
    run['done'].append(goal_id)
    _event(run, 'goal_satisfied', goalId=goal_id, outcome='ranked_selection', evidence=[ref])
    if expected_kind == 'todo':
        _propagate_verified_todo(run, store, goal_id, ref)
    else:
        for dependent in run['goals']:
            if (goal_id in dependent.get('depends_on', [])
                    and (dependent.get('kind') == 'create'
                         or (dependent.get('completion') or {}).get('evidence') == 'notice_detail')):
                _choose(run, store, dependent['id'], ref, confirmed=True)
    return True


def _allowed_read_sources(run, goal_id):
    """Limit implicit typed-reference binding to this goal and its dependencies."""
    allowed_goals = _dependency_ids(run, goal_id, include_self=True)
    return {proof['action_id'] for proof in run.get('read_proofs', {}).values()
            if proof.get('goal_id') in allowed_goals}


def _allowed_reference_refs(run, goal_id):
    selected = run.get('selected_facts', {}).get(goal_id, {})
    confirmed = run.get('confirmed_selections', {}).get(goal_id, {})
    return set(selected.values()) | set(confirmed.values())


def _compile(run, action, store):
    compiled = compile_action(
        action, store, now=datetime.fromisoformat(run['now']), action_id=run['action_id'],
        allowed_sources=_allowed_read_sources(run, action.goal_id),
        allowed_refs=_allowed_reference_refs(run, action.goal_id),
        invalidated_refs=set(run.get('invalidated_refs', [])),
    )
    if compiled.step and compiled.step.tool.value == 'schedule_mutation':
        validate_schedule_grid(
            start=compiled.step.args.get('start'), duration=compiled.step.args.get('duration'),
        )
    return compiled


def _apply_schedule_context(action, goal):
    context = goal.get('schedule') or {}
    if not context:
        return action
    raw = action.model_dump()
    if action.kind == 'create_todo' and context.get('target_intent') == 'new':
        raw['title'] = context.get('title')
    elif action.kind == 'resolve_todo' and context.get('target_intent') == 'existing':
        raw['query'] = context.get('query')
    elif action.kind in {'place_schedule', 'move_schedule'}:
        raw['start'] = deepcopy(context.get('start'))
        raw['duration'] = (None if context.get('duration_source') == 'existing'
                           else context.get('duration'))
    elif action.kind == 'resize_schedule':
        raw['duration'] = context.get('duration')
    return parse_action(raw)


def _schedule_input_issues(schedule):
    """Return user-owned schedule slots that must be corrected before writes."""
    if not isinstance(schedule, dict):
        return []
    issues = []
    duration = schedule.get('duration')
    if duration is not None:
        try:
            validate_schedule_grid(duration=duration)
        except (InputValueError, TypeError):
            issues.append('duration')
    start = schedule.get('start')
    if isinstance(start, dict):
        start = start.get('time')
        if start is None:
            issues.append('start')
        if isinstance(start, str):
            start = f'2000-01-01T{start}:00+09:00' if len(start) == 5 else f'2000-01-01T{start}+09:00'
    if start is not None:
        try:
            validate_schedule_grid(start=start)
        except (InputValueError, TypeError):
            issues.append('start')
    return issues


def _missing_schedule_fields(goal):
    schedule = goal.get('schedule')
    if not isinstance(schedule, dict):
        return []
    if goal.get('kind') in {'place', 'move'}:
        fields = ['start'] if schedule.get('start') is None else []
        if (schedule.get('duration') is None
                and schedule.get('duration_source') != 'existing'):
            fields.append('duration')
        return fields
    if goal.get('kind') == 'resize' and schedule.get('duration') is None:
        return ['duration']
    return []


def _existing_duration(action, goal, run, store):
    """Bind duration preservation to the verified selected Todo, never model text."""
    context = goal.get('schedule') or {}
    if (action.kind not in {'place_schedule', 'move_schedule'}
            or context.get('duration_source') != 'existing' or action.duration is not None):
        return action
    selected = run.get('selected_facts', {}).get(action.goal_id, {}).get('todo')
    if not selected:
        return action
    todo = store.resolve(selected, kind='todo')
    try:
        starts_at = datetime.fromisoformat(str(todo.get('startsAt')).replace('Z', '+00:00'))
        ends_at = datetime.fromisoformat(str(todo.get('endsAt')).replace('Z', '+00:00'))
        minutes = int((ends_at - starts_at).total_seconds() // 60)
        validate_schedule_grid(duration=minutes)
    except (TypeError, ValueError, InputValueError):
        return action
    return parse_action({**action.model_dump(), 'duration': minutes})


def _public_approval_action(payload, *, goal_id=None, target_from_goal=None, duration_source=None):
    action = {'tool': payload['tool'], 'operation': payload['operation'], 'args': deepcopy(payload['args'])}
    if duration_source or payload.get('durationSource'):
        action['durationSource'] = duration_source or payload['durationSource']
    if goal_id:
        action['goalId'] = goal_id
    if target_from_goal:
        action['targetFromGoal'] = target_from_goal
        action['args'].pop('todoId', None)
        action['args'].pop('itemId', None)
    return action


def _approval_value(key, value):
    if key == 'completed':
        return '완료' if value else '미완료'
    return str(value)


def _approval_line(action, *, fallback_title=None, before=None):
    args, operation = action.get('args', {}), action.get('operation')
    previous = before if isinstance(before, dict) else {}
    title = previous.get('title') or args.get('title') or fallback_title or 'Todo'
    if operation == 'create':
        return f'{title} Todo 생성'
    if operation == 'update':
        labels = {'title': '제목', 'subject': '과목', 'dueDate': '마감', 'completed': '완료 상태'}
        previous_keys = {'dueDate': 'dueAt'}
        changes = []
        for key in ('title', 'subject', 'dueDate', 'completed'):
            if key not in args:
                continue
            old = previous.get(previous_keys.get(key, key))
            new = args[key]
            if old is None:
                changes.append(f'{labels[key]} {_approval_value(key, new)}')
            else:
                changes.append(
                    f'{labels[key]} {_approval_value(key, old)} → {_approval_value(key, new)}'
                )
        suffix = ': ' + ', '.join(changes) if changes else ''
        return f'{title} Todo 수정{suffix}'
    if operation == 'delete':
        return f'{title} {OPERATION_LABELS[operation]}'
    if operation == 'remove':
        return f'{title} {OPERATION_LABELS[operation]}'
    if operation in {'place', 'move', 'resize'}:
        if operation == 'resize' and args.get('duration') is not None:
            return f'{title} 일정 시간 변경: {args["duration"]}분'
        if operation == 'move' and args.get('date') and not args.get('start'):
            return f'{title} 일정 이동: {args["date"]}'
        start = args.get('start')
        if isinstance(start, str):
            try:
                point = datetime.fromisoformat(start.replace('Z', '+00:00'))
                duration = args.get('duration') or 60
                end = point + timedelta(minutes=duration)
                label = {'place': '배치', 'move': '이동', 'resize': '시간 변경'}[operation]
                suffix = (' (기본 1시간)'
                          if action.get('durationSource') == 'default' and duration == 60 else '')
                return f'{title} 일정 {label}: {point:%Y-%m-%d %H:%M}–{end:%H:%M}{suffix}'
            except ValueError:
                pass
    return f'{title} {OPERATION_LABELS.get(operation, "변경")}'


def _validate_references(value, invalidated):
    """Check the whole typed action before any reference can be resolved."""
    if isinstance(value, dict):
        if value.get('ref') in invalidated:
            raise ValueError('invalidated reference requires a fresh read: ' + value['ref'])
        for item in value.values():
            _validate_references(item, invalidated)
    elif isinstance(value, list):
        for item in value:
            _validate_references(item, invalidated)


def build_graph_v3(client, cookie, *, planner, checkpointer=None, journal=None, owner=None, thread_id=''):
    saver = checkpointer if checkpointer is not None else DEFAULT_CHECKPOINTER
    ledger = journal if journal is not None else DEFAULT_JOURNAL
    principal = owner or owner_key_from_cookie(cookie)

    async def initialize(state):
        run = deepcopy(state['run'])
        feedback = None
        error_type = 'ValidationError'
        for attempt in range(3):
            try:
                run['llm_calls'] += 1
                plan = await planner.goals(
                    run['question'], now=datetime.fromisoformat(run['now']),
                    history=run['history'], feedback=feedback,
                )
                plan = GoalPlan.model_validate(plan)
                run['goals'] = [g.model_dump() for g in plan.goals]
                run['failed_goals'] = {g.id: '지원하지 않는 작업: ' + g.description for g in plan.goals if g.kind == 'unsupported'}
                _block_dependents(run)
                _event(run, 'goals_created', goals=run['goals'])
                break
            except ValueError as exc:
                error_type = type(exc).__name__
                feedback = str(exc)[:1000]
                _event(run, 'goal_plan_rejected', attempt=attempt + 1, reason=feedback)
            except Exception as exc:
                error_type = type(exc).__name__
                _event(run, 'goal_plan_failed', attempt=attempt + 1, reason=error_type)
                _stop(run, '요청을 안전하게 해석하지 못했습니다. 표현을 바꿔 다시 요청해 주세요.')
                break
        else:
            _stop(run, '요청을 안전하게 해석하지 못했습니다. 표현을 바꿔 다시 요청해 주세요.')
        return {'run': run}

    async def advance(state):
        run = deepcopy(state['run'])
        if len(run['done']) + len(run['failed_goals']) == len(run['goals']):
            if run['failed_goals']:
                _stop(run, '\n'.join(run['failed_goals'].values()))
            else:
                run['status'] = 'satisfied'
            return {'run': run}
        if run['steps'] >= 24 or run['llm_calls'] >= 16:
            _stop(run, '실행 상한에 도달했습니다.')
            return {'run': run}
        store = FactStore(run['id'], run['facts'])
        try:
            if run['action'] is None:
                run['llm_calls'] += 1
                action = await planner.next_action(deepcopy(run))
                action = parse_action(action.model_dump() if hasattr(action, 'model_dump') else action)
                goal = _goal(run, action.goal_id)
                if action.kind in {'place_schedule', 'move_schedule', 'resize_schedule'}:
                    invalid_fields = _schedule_input_issues(goal.get('schedule'))
                    if invalid_fields:
                        run['action'] = action.model_dump(mode='json')
                        run['action_id'] = f"{action.goal_id}:{KINDS[action.kind][1]}"
                        _pending(run, 'fields', fields=invalid_fields,
                                 schedule_goal_id=action.goal_id)
                        return {'run': run}
                action = _apply_schedule_context(action, goal)
                if action.goal_id in run['done']:
                    ready = ready_goals(run['goals'], run['done'], run['failed_goals'])
                    choices = ', '.join(
                        f"{item['id']} ({item['kind']}: {item['description']})" for item in ready
                    ) or 'none'
                    raise ValueError(
                        f'goal already satisfied: {action.goal_id}; '
                        f'choose a ready unsatisfied goal: {choices}'
                    )
                unresolved = [dep for dep in goal.get('depends_on', []) if dep not in run['done']]
                if action.goal_id in run['failed_goals']:
                    raise ValueError('goal is blocked by a failed dependency')
                if unresolved:
                    read_dependencies = [
                        dep for dep in unresolved if _goal(run, dep)['kind'] in ('read', 'compare')
                    ]
                    guidance = (
                        '; satisfy typed read evidence or complete legacy read/compare dependencies with answer'
                        if read_dependencies else ''
                    )
                    raise ValueError(
                        'goal is blocked by unresolved dependencies: '
                        + ', '.join(unresolved)
                        + guidance
                    )
                if action.kind in MUTATION_GOALS and goal['kind'] != MUTATION_GOALS[action.kind]:
                    raise ValueError('mutation does not match immutable goal')
                if hasattr(action, 'period') and action.period is None:
                    completion = goal.get('completion') or {}
                    period = completion.get('period')
                    if period is None and completion.get('evidence') in {'planner', 'deadlines', 'schedule'}:
                        current = datetime.fromisoformat(run['now']).date()
                        period = {
                            'kind': 'range', 'startDate': current.isoformat(),
                            'endDate': (current + timedelta(days=13)).isoformat(),
                        }
                    if period is not None:
                        action = parse_action({
                            **action.model_dump(), 'period': deepcopy(period),
                        })
                run['action'] = action.model_dump(mode='json')
                run['action_id'] = f"{action.goal_id}:{KINDS[action.kind][1]}" if action.kind in MUTATION_GOALS else uuid.uuid4().hex
            else:
                action = parse_action(run['action'])
            _validate_references(action.model_dump(), set(run['invalidated_refs']))
            if action.kind in MUTATION_GOALS:
                # Search/clarification detours never create a new write identity.
                run['action_id'] = f"{action.goal_id}:{KINDS[action.kind][1]}"
            if action.kind == 'answer':
                goal = _goal(run, action.goal_id)
                if goal['kind'] not in ('read', 'compare'):
                    raise ValueError('a mutation goal cannot be completed by an answer')
                if goal['kind'] == 'read' and goal.get('completion') is not None:
                    raise ValueError('typed read goals are completed only by verified engine evidence')
                values = [store.resolve(ref.ref, field=ref.field) for ref in action.evidence]
                summary = comparison_summary(run, action) if goal['kind'] == 'compare' else visible_summary(values)
                run['summaries'].append(summary)
                run['done'].append(action.goal_id)
                _event(run, 'goal_satisfied', goalId=action.goal_id, evidence=[r.ref for r in action.evidence])
                run['action'] = None
            elif action.kind == 'no_change':
                run['summaries'].append(no_change_summary(run, action))
                run['done'].append(action.goal_id)
                _event(run, 'goal_satisfied', goalId=action.goal_id, outcome='no_change', evidence=[action.evidence.ref])
                run['action'] = None
            elif action.kind == 'select':
                refs = [ref.ref for ref in action.candidates]
                if set(refs) & set(run['invalidated_refs']):
                    raise ValueError('candidate snapshot was invalidated; use current search results')
                values = [store.resolve(ref) for ref in refs]
                if action.rule == 'user' and len(refs) > 1:
                    reused = reusable_confirmation(run, store, action.goal_id, refs)
                    if reused is not None:
                        _choose(run, store, action.goal_id, reused)
                        _complete_ranked_selection(run, store, action.goal_id, reused)
                        _event(run, 'selection_reused', goalId=action.goal_id, ref=reused)
                        run['action'] = None
                    else:
                        _pending(run, 'selection', candidates=[{'ref': ref, 'value': value} for ref, value in zip(refs, values)])
                else:
                    if action.rule == 'urgent':
                        fact_entries = store.snapshot()
                        kinds = [fact_entries[ref]['kind'] for ref in refs]
                        if all(kind == 'notice' for kind in kinds):
                            _pending(run, 'selection', candidates=[
                                {'ref': ref, 'value': value} for ref, value in zip(refs, values)
                            ])
                            return {'run': run}
                        if any(kind != 'todo' for kind in kinds):
                            pairs = [(ref, value) for ref, value, kind in zip(refs, values, kinds)
                                     if kind == 'todo' and isinstance(value, dict)]
                            if not pairs:
                                raise ValueError('urgent selection requires Todo candidates')
                            refs, values = map(list, zip(*pairs))
                        if any(not value.get('deadlineKnown') for value in values):
                            raise ValueError('deadline semantics require clarification before ranking')
                        eligible = [i for i, value in enumerate(values) if not value.get('completed')]
                        if not eligible:
                            raise ValueError('완료되지 않은 마감 Todo가 없습니다.')
                        soonest = min(values[i]['dueAt'] for i in eligible)
                        tied = [i for i in eligible if values[i]['dueAt'] == soonest]
                        if len(tied) > 1:
                            _pending(run, 'selection', candidates=[{'ref': refs[i], 'value': values[i]} for i in tied])
                            return {'run': run}
                        selected = tied[0]
                    elif action.rule in ('earliest', 'latest'):
                        from .v3.facts import select_slot
                        chosen = select_slot(values, order=action.rule)
                        selected = values.index(chosen)
                    else:
                        selected = 0
                    _choose(run, store, action.goal_id, refs[selected])
                    _complete_ranked_selection(run, store, action.goal_id, refs[selected])
                    run['action'] = None
            elif action.kind == 'extract_fact':
                from .v3.facts import accept_fact
                before = store.snapshot()
                ref = accept_fact(store, action.source.ref, action.value, action.quote, now=run['now'])
                after = store.snapshot()
                if ref in before:
                    raise ValueError(
                        f'fact already accepted: {ref}; complete read/compare goal '
                        f'{action.goal_id} with answer using this evidence'
                    )
                _event(run, 'fact_accepted', ref=ref)
                run['facts'] = after
                _complete_verified_reads(run)
                run['action'] = None
            else:
                confirmed = {k: v for k, v in run['confirmed_fields'].get(action.goal_id, {}).items()
                    if k in type(action).model_fields
                    and (action.kind in MUTATION_GOALS or getattr(action, k) is None)}
                if confirmed:
                    action = parse_action({**action.model_dump(), **confirmed})
                    run['action'] = action.model_dump(mode='json')
                # A confirmed choice is authoritative for this goal, not a hint
                # the next model call may silently replace.
                selected = run['selection'].get(action.goal_id)
                if selected and hasattr(action, 'target'):
                    if action.target is not None and action.target.ref != selected:
                        raise ValueError('confirmed target cannot be replaced')
                    raw = action.model_dump()
                    raw['target'] = {'ref': selected}
                    action = parse_action(raw)
                    run['action'] = action.model_dump(mode='json')
                if hasattr(action, 'target'):
                    if run.get('target_reselection', {}).get(action.goal_id):
                        # A model-proposed old reference cannot stand in for a
                        # new target choice after an explicit intent change.
                        action = parse_action({**action.model_dump(), 'target': None})
                        run['action'] = action.model_dump(mode='json')
                    if action.target and action.target.ref in run['invalidated_refs']:
                        raise ValueError('target was rejected or changed; resolve it again')
                    candidates = run['candidates'].get(action.goal_id, [])
                    if not selected and len(candidates) > 1:
                        _pending(run, 'selection', candidates=[{'ref': ref, 'value': store.resolve(ref)} for ref in candidates])
                        return {'run': run}
                    if not selected and action.target is None:
                        if len(candidates) == 1:
                            _choose(run, store, action.goal_id, candidates[0])
                            action = parse_action({**action.model_dump(), 'target': {'ref': candidates[0]}})
                            run['action'] = action.model_dump(mode='json')
                        else:
                            # Ask a search phrase, never an internal entity ID.
                            run['suspended_action'] = run['action']
                            run['action'] = {'kind': 'resolve_todo', 'goal_id': action.goal_id, 'query': None}
                            _pending(run, 'fields', fields=['query'])
                            return {'run': run}
                action = _existing_duration(action, _goal(run, action.goal_id), run, store)
                run['action'] = action.model_dump(mode='json')
                _validate_references(action.model_dump(), set(run['invalidated_refs']))
                compiled = _compile(run, action, store)
                if compiled.missing:
                    if {'notice', 'planner'} & set(compiled.missing):
                        raise ValueError('read missing entities first and use registered notice/planner references')
                    _pending(run, 'fields', fields=compiled.missing)
                elif compiled.mutation:
                    from .v3.mutations import prepare_mutation
                    validate_mutation_condition(run, action)
                    before = await prepare_mutation(client, cookie, compiled.step)
                    payload = {'tool': compiled.step.tool.value, 'operation': compiled.step.operation.value, 'args': compiled.step.args, 'before': before}
                    grant = run.get('batch_approval')
                    if grant and grant.get('goalId') == action.goal_id:
                        expected = grant['action']
                        actual_args = {key: value for key, value in compiled.step.args.items()
                                       if key not in {'todoId', 'itemId'}}
                        selected_ref = run.get('selected_facts', {}).get(action.goal_id, {}).get('todo')
                        selected_entry = run.get('facts', {}).get(selected_ref, {})
                        expected_source = f"{grant['targetFromGoal']}:{KINDS['create_todo'][1]}"
                        if (compiled.step.tool.value == expected['tool']
                                and compiled.step.operation.value == expected['operation']
                                and actual_args == expected['args']
                                and selected_entry.get('source') == expected_source):
                            run['approved'] = {'payload': payload, 'before': before, 'batch': []}
                            run.pop('batch_approval', None)
                            _event(run, 'batch_approval_reused', goalId=action.goal_id, payload=payload)
                        else:
                            run.pop('batch_approval', None)
                            _pending(run, 'approval', before=before, payload=payload)
                    else:
                        batch, prefetched = [], None
                        if action.kind == 'create_todo':
                            dependents = [goal for goal in run['goals']
                                if goal.get('kind') in {'place', 'move', 'resize', 'remove'}
                                and goal.get('depends_on') == [action.goal_id]
                                and goal['id'] not in run['done']]
                            if len(dependents) == 1:
                                has_schedule_context = isinstance(dependents[0].get('schedule'), dict)
                                required_fields = list(dict.fromkeys(
                                    _schedule_input_issues(dependents[0].get('schedule'))
                                    + _missing_schedule_fields(dependents[0])
                                ))
                                if required_fields:
                                    _pending(run, 'fields', fields=required_fields,
                                             schedule_goal_id=dependents[0]['id'])
                                    return {'run': run}
                                preview_run = deepcopy(run)
                                preview_store = FactStore(preview_run['id'], preview_run['facts'])
                                pending_todo = {
                                    'id': '__pending_created_todo__', 'type': 'PERSONAL_TODO',
                                    'title': compiled.step.args['title'], 'dueAt': compiled.step.args.get('dueDate'),
                                    'allDay': compiled.step.args.get('allDay', True), 'completed': False,
                                    'inLibrary': True,
                                }
                                preview_ref = preview_store.add('todo', pending_todo, run['action_id'], confirmed=True)
                                preview_run['done'].append(action.goal_id)
                                _propagate_verified_todo(preview_run, preview_store, action.goal_id, preview_ref)
                                preview_run['facts'] = preview_store.snapshot()
                                preview_run['llm_calls'] += 1
                                proposed = await planner.next_action(deepcopy(preview_run))
                                proposed = parse_action(
                                    proposed.model_dump() if hasattr(proposed, 'model_dump') else proposed
                                )
                                proposed = _apply_schedule_context(proposed, dependents[0])
                                run['llm_calls'] = preview_run['llm_calls']
                                valid_mutation = bool(
                                    proposed and proposed.kind in MUTATION_GOALS
                                    and MUTATION_GOALS[proposed.kind] == dependents[0]['kind']
                                )
                                if (has_schedule_context
                                        and (proposed.goal_id != dependents[0]['id'] or not valid_mutation)):
                                    raise ValueError('dependent schedule proposal is invalid')
                                if proposed and proposed.goal_id == dependents[0]['id'] and (
                                        proposed.kind not in MUTATION_GOALS or valid_mutation):
                                    prefetched = proposed.model_dump(mode='json')
                                if proposed and proposed.goal_id == dependents[0]['id'] and valid_mutation:
                                    try:
                                        selected = preview_run['selection'].get(proposed.goal_id)
                                        if selected and hasattr(proposed, 'target'):
                                            raw = proposed.model_dump()
                                            raw['target'] = {'ref': selected}
                                            proposed = parse_action(raw)
                                        preview_run['action_id'] = f"{proposed.goal_id}:{KINDS[proposed.kind][1]}"
                                        preview_compiled = _compile(preview_run, proposed, preview_store)
                                        if preview_compiled.mutation and not preview_compiled.missing:
                                            preview_payload = {'tool': preview_compiled.step.tool.value,
                                                'operation': preview_compiled.step.operation.value,
                                                'args': {key: value for key, value in preview_compiled.step.args.items()
                                                         if key not in {'todoId', 'itemId'}}}
                                            preview_schedule = dependents[0].get('schedule') or {}
                                            if preview_schedule.get('duration_source'):
                                                preview_payload['durationSource'] = preview_schedule['duration_source']
                                            batch = [{'goalId': proposed.goal_id, 'targetFromGoal': action.goal_id,
                                                'action': proposed.model_dump(mode='json'), 'approval': preview_payload}]
                                    except InputValueError as exc:
                                        invalid_fields = _schedule_input_issues(
                                            dependents[0].get('schedule')
                                        ) or ['start', 'duration']
                                        run['feedback'] = str(exc)
                                        _pending(run, 'fields', fields=invalid_fields,
                                                 schedule_goal_id=dependents[0]['id'])
                                        return {'run': run}
                                    except Exception:
                                        if has_schedule_context:
                                            raise ValueError('dependent schedule proposal could not be compiled')
                                        prefetched = None
                                        batch = []
                        _pending(run, 'approval', before=before, payload=payload, batch=batch,
                                 prefetch=prefetched)
                else:
                    signature = payload_fingerprint(run['action'])
                    if signature in run['seen']:
                        raise ValueError('same read action would make no progress')
                    output = await execute_read(client, cookie, compiled.step)
                    refs = ingest_result(store, compiled.step.tool.value, output, run['action_id'])
                    run['facts'] = store.snapshot()
                    if action.kind == 'resolve_todo':
                        run['candidates'][action.goal_id] = [ref for ref in refs if run['facts'][ref]['kind'] == 'todo']
                    run['seen'].append(signature)
                    run['results'].append({'goalId': action.goal_id, 'tool': compiled.step.tool.value,
                        'output': output, 'refs': refs, 'input': deepcopy(compiled.step.args), 'actionId': run['action_id']})
                    record_read_proof(run, action, refs)
                    if action.kind == 'resolve_todo' and (selected_ref := run['selection'].get(action.goal_id)):
                        # Fresh source-specific refs may change while the chosen
                        # backend object does not. Rebind identity, never title.
                        selected_value = store.resolve(selected_ref, kind='todo')
                        matches = []
                        for ref in run['candidates'][action.goal_id]:
                            candidate = store.resolve(ref, kind='todo')
                            if (candidate['id'], candidate.get('type')) == (
                                selected_value['id'], selected_value.get('type'),
                            ):
                                matches.append(ref)
                        if len(matches) == 1 and matches[0] != selected_ref:
                            fresh_ref = matches[0]
                            run['selection'][action.goal_id] = fresh_ref
                            run['selected_facts'].setdefault(action.goal_id, {})['todo'] = fresh_ref
                            confirmed = run['confirmed_selections'].get(action.goal_id, {})
                            if confirmed.get('todo') == selected_ref:
                                confirmed['todo'] = fresh_ref
                            _event(run, 'selection_refreshed', goalId=action.goal_id,
                                previousRef=selected_ref, ref=fresh_ref, targetId=selected_value['id'])
                    run['outputs'][run['action_id']] = output
                    _event(run, 'read_succeeded', goalId=action.goal_id, tool=compiled.step.tool.value, refs=refs)
                    _complete_verified_reads(run)
                    run['steps'] += 1
                    run['action'] = run.pop('suspended_action', None)
            run['repair_count'] = 0
            run.pop('feedback', None)
        except Exception as exc:
            run['repair_count'] += 1
            run['feedback'] = str(exc)[:1000]
            _event(run, 'proposal_rejected', reason=run['feedback'])
            run['action'] = None
            if run['repair_count'] > 2:
                _stop(run, '검증 오류를 해결하지 못했습니다: ' + run['feedback'])
        return {'run': run}

    async def receive(state):
        run = deepcopy(state['run'])
        pending = run['pending']
        # No side effect before interrupt: this node is re-entered on resume.
        reply = interrupt(deepcopy(pending))
        store = FactStore(run['id'], run['facts'])
        try:
            if not isinstance(reply, dict) or reply.get('interruptId') != pending['id']:
                raise ValueError('interrupt mismatch')
            _event(run, 'input_received', interruptId=pending['id'], reply={k: v for k, v in reply.items() if k != 'interruptId'})
            reply = await interpret_reply(planner, reply, pending, run)
            if reply.get('cancel') is True or reply.get('approved') is False:
                _stop(run, '', 'cancelled')
            elif reply.get('intentChange'):
                await change_intent(run, reply['intentChange'])
            elif pending['kind'] == 'approval':
                if reply.get('approved') is not True:
                    raise ValueError('explicit approval required')
                run['approved'] = deepcopy(pending)
                if pending.get('batch'):
                    grant = pending['batch'][0]
                    run['batch_approval'] = {
                        'goalId': grant['goalId'], 'targetFromGoal': grant['targetFromGoal'],
                        'action': grant['approval'], 'plannedAction': grant['action'],
                    }
                run['pending'] = None
                run['no_progress'] = 0
                _event(run, 'approved', interruptId=pending['id'], payload=pending['payload'])
            elif pending['kind'] == 'selection':
                if 'requery' in reply:
                    query = reply['requery']
                    if not isinstance(query, str) or not query.strip():
                        raise ValueError('새 검색어를 입력해 주세요.')
                    goal_id = run['action']['goal_id']
                    candidates = pending['candidates']
                    kind = store.snapshot()[candidates[0]['ref']]['kind']
                    if kind not in ('todo', 'notice'):
                        raise ValueError('이 후보는 검색 대신 새 조건이 필요합니다.')
                    run['invalidated_refs'].extend(c['ref'] for c in candidates)
                    run['selection'].pop(goal_id, None)
                    run['candidates'].pop(goal_id, None)
                    run['selected_facts'].get(goal_id, {}).pop(kind, None)
                    run.get('confirmed_selections', {}).get(goal_id, {}).pop(kind, None)
                    run['seen'] = []
                    run['confirmed_fields'].get(goal_id, {}).pop('query', None)
                    if run['action']['kind'] != 'select':
                        run['suspended_action'] = {**run['action'], 'target': None}
                    run['action'] = {'kind': 'resolve_todo' if kind == 'todo' else 'search_notices', 'goal_id': goal_id, 'query': query}
                    run['action_id'] = uuid.uuid4().hex
                    run['pending'] = None
                    run['no_progress'] = 0
                    _event(run, 'search_changed', query=query, goalId=goal_id)
                    return {'run': run}
                choice = reply.get('selection')
                if type(choice) is not int or not 1 <= choice <= len(pending['candidates']):
                    raise ValueError('candidate choice must be a displayed index')
                candidate = pending['candidates'][choice - 1]
                goal_id = run['action']['goal_id']
                _choose(run, store, goal_id, candidate['ref'], confirmed=True)
                _complete_ranked_selection(run, store, goal_id, candidate['ref'])
                if run['action']['kind'] == 'select':
                    run['action'] = None
                elif 'target' in run['action']:
                    run['action']['target'] = {'ref': candidate['ref']}
                run['pending'] = None
                run['no_progress'] = 0
            else:
                fields = reply.get('fields')
                if not isinstance(fields, dict) or not fields or set(fields) - set(pending['fields']):
                    raise ValueError('only requested fields may be filled')
                if any(key in ('target', 'notice', 'planner') for key in fields):
                    raise ValueError('entity inputs require candidate selection, not raw IDs')
                if any(value is None or isinstance(value, str) and not value.strip() for value in fields.values()):
                    raise ValueError('요청한 값을 비워 둘 수 없습니다.')
                fields = normalize_fields(fields)
                if pending.get('scheduleGoalId'):
                    schedule_goal = _goal(run, pending['scheduleGoalId'])
                    schedule = deepcopy(schedule_goal.get('schedule') or {})
                    schedule.update(deepcopy(fields))
                    if 'start' in fields:
                        schedule['start_source'] = 'user'
                    if 'duration' in fields:
                        schedule['duration_source'] = 'user'
                    validate_schedule_grid(
                        start=schedule.get('start'), duration=schedule.get('duration'),
                    )
                    schedule_goal['schedule'] = schedule
                    GoalPlan.model_validate({'goals': run['goals']})
                    run['action'] = None
                    run['pending'] = None
                    run['no_progress'] = 0
                    _event(run, 'schedule_slots_confirmed', goalId=schedule_goal['id'], fields=fields)
                    return {'run': run}
                raw = {**run['action'], **fields}
                if raw.get('kind') in {'place_schedule', 'move_schedule', 'resize_schedule'}:
                    validate_schedule_grid(start=raw.get('start'), duration=raw.get('duration'))
                updated = parse_action(raw)
                _validate_references(updated.model_dump(), set(run['invalidated_refs']))
                _compile(run, updated, store)
                run['action'] = updated.model_dump(mode='json')
                run['confirmed_fields'].setdefault(updated.goal_id, {}).update(deepcopy(fields))
                run['pending'] = None
                run['no_progress'] = 0
                _event(run, 'slots_confirmed', fields=fields)
        except Exception as exc:
            run['no_progress'] += 1
            run['feedback'] = str(exc)
            _event(run, 'input_rejected', reason=str(exc))
            if run['no_progress'] >= 2:
                public_error = public_input_feedback(pending.get('fields', []), str(exc))
                _stop(run, '필요한 입력을 확인하지 못했습니다. ' + (public_error or '다시 입력해 주세요.'))
            else:
                run['pending']['id'] = uuid.uuid4().hex
        return {'run': run}

    async def change_intent(run, question):
        if not isinstance(question, str) or not question.strip():
            raise ValueError('new intent must be text')
        if run['llm_calls'] >= 16:
            raise ValueError('model call limit')
        active_id = run['action']['goal_id']
        affected = {active_id}
        for _ in run['goals']:
            for dependent in run['goals']:
                if dependent['id'] not in run['done'] and set(dependent.get('depends_on', [])) & affected:
                    affected.add(dependent['id'])
        old_goals = {g['id']: g for g in run['goals']}
        selected = run['selection'].get(active_id) or (run['action'].get('target') or {}).get('ref')
        target = None
        if selected and selected not in run['invalidated_refs']:
            target = {'ref': selected, 'value': FactStore(run['id'], run['facts']).resolve(selected, kind='todo')}
        run['llm_calls'] += 1
        from .v3.models import GoalRevision
        revision = GoalRevision.model_validate(await planner.revise(question,
            active_goal_id=active_id, affected_goals=[deepcopy(g) for g in run['goals'] if g['id'] in affected],
            completed_goals=[deepcopy(g) for g in run['goals'] if g['id'] in run['done']],
            confirmed_target=target, now=datetime.fromisoformat(run['now']), history=run['history']))
        replacements = {g.id: g.model_dump() for g in revision.goals}
        if set(replacements) != affected or len(replacements) != len(revision.goals):
            raise ValueError('revision must preserve every affected unfinished goal ID')
        for identifier, replacement in replacements.items():
            boundary = set(old_goals[identifier].get('depends_on', [])) - affected
            if set(replacement.get('depends_on', [])) - affected - boundary:
                raise ValueError('revision cannot add dependencies outside its scope')
            replacement['depends_on'] = sorted(set(replacement.get('depends_on', [])) | boundary)
        merged = [replacements.get(g['id'], g) for g in run['goals']]
        # Validate the whole graph before replacing authoritative goals.
        GoalPlan.model_validate({'goals': merged})
        run['goals'] = merged
        for identifier in affected:
            _clear_choices(run, identifier)
            run['confirmed_fields'].pop(identifier, None)
            run['failed_goals'].pop(identifier, None)
            if replacements[identifier]['kind'] == 'unsupported':
                run['failed_goals'][identifier] = '지원하지 않는 작업: ' + replacements[identifier]['description']
        run['read_proofs'] = {ref: proof for ref, proof in run.get('read_proofs', {}).items()
                              if proof['goal_id'] not in affected}
        if revision.target_behavior == 'preserve' and target:
            _choose(run, FactStore(run['id'], run['facts']), active_id, selected, confirmed=True)
        elif replacements[active_id]['kind'] in {'update', 'delete', 'place', 'move', 'resize', 'remove'}:
            run.setdefault('target_reselection', {})[active_id] = True
        _block_dependents(run)
        run['question'] += '\n사용자 변경: ' + question
        run['action'] = None
        run.pop('suspended_action', None)
        run['pending'] = None
        run['no_progress'] = 0
        run.pop('approved', None)
        run.pop('batch_approval', None)
        run['seen'] = []
        if len(affected) > 1:
            _event(run, 'dependent_goals_invalidated', goalIds=sorted(affected - {active_id}))
        _event(run, 'intent_changed', goal=replacements[active_id], replannedGoals=list(replacements.values()),
            targetBehavior=revision.target_behavior)

    async def write(state):
        from .v3.mutations import execute_mutation
        run = deepcopy(state['run'])
        execution_started = False
        try:
            approved = run.pop('approved')
            action = parse_action(run['action'])
            _validate_references(action.model_dump(), set(run['invalidated_refs']))
            validate_mutation_condition(run, action)
            store = FactStore(run['id'], run['facts'])
            compiled = _compile(run, action, store)
            _event(run, 'write_attempt', actionId=run['action_id'], payload=approved['payload'])
            execution_started = True
            result = await execute_mutation(client, cookie, compiled.step, before=approved['before'], journal=ledger,
                owner=principal, thread_id=thread_id, run_id=run['id'], action_id=run['action_id'],
                approval={'fingerprint': payload_fingerprint(approved['payload'])})
        except Exception as exc:
            # A journal failure may occur after dispatch or even after readback.
            # Do not touch the failing ledger again or leave a retryable node.
            status = 'unknown' if execution_started else 'failed'
            _event(run, 'write_interrupted', actionId=run['action_id'], status=status, errorType=type(exc).__name__)
            run.pop('approved', None)
            run['action'] = None
            _stop(run, '저장 작업 검증 중 오류가 발생해 중단했습니다. 저장 작업은 자동 재시도하지 않습니다.', status)
            return {'run': run}
        _event(run, 'write_verified', actionId=run['action_id'], result=result)
        run['steps'] += 1
        if result['status'] == 'succeeded':
            output = result['output']
            todo_ref = None
            if isinstance(output.get('todo'), dict) and output.get('status') != 'deleted':
                todo_ref = store.add('todo', output['todo'], run['action_id'], confirmed=True)
            if action.kind in {'create_todo', 'update_todo'} and todo_ref:
                _propagate_verified_todo(run, store, action.goal_id, todo_ref)
            run['facts'] = store.snapshot()
            run['outputs'][run['action_id']] = output
            run['results'].append({'goalId': action.goal_id, 'tool': compiled.step.tool.value, 'output': output})
            run['done'].append(action.goal_id)
            grant = run.get('batch_approval')
            if grant and grant.get('targetFromGoal') == action.goal_id and todo_ref:
                planned = deepcopy(grant['plannedAction'])
                planned['target'] = {'ref': todo_ref}
                run['action'] = planned
                run['action_id'] = f"{grant['goalId']}:{grant['action']['operation']}"
            elif approved.get('prefetch'):
                run['action'] = approved['prefetch']
                prefetched = parse_action(run['action'])
                run['action_id'] = (f"{prefetched.goal_id}:{KINDS[prefetched.kind][1]}"
                                    if prefetched.kind in MUTATION_GOALS else uuid.uuid4().hex)
            else:
                run['action'] = None
        elif result['status'] == 'stale':
            affected = [ref for ref, fact in run['facts'].items() if fact['kind'] in ('todo', 'planner', 'slot', 'slots')]
            run['invalidated_refs'] = list(set(run['invalidated_refs'] + affected))
            _clear_choices(run, action.goal_id)
            run['action'] = None
            run['feedback'] = '승인 후 대상이 변경되었습니다. 새 상태를 조회하고 재승인하세요.'
            run['seen'] = []
        else:
            _stop(run, result.get('error') or '저장 검증에 실패했습니다.', 'unknown' if result['status'] == 'unknown' else 'failed')
        return {'run': run}

    def route(state):
        run = state['run']
        if run['status'] != 'running':
            return END
        if run.get('approved'):
            return 'write'
        return 'receive' if run['pending'] else 'advance'

    builder = StateGraph(GraphV3State)
    builder.add_node('initialize', initialize)
    builder.add_node('advance', advance)
    builder.add_node('receive', receive)
    builder.add_node('write', write)
    builder.add_edge(START, 'initialize')
    for node in ('initialize', 'advance', 'receive', 'write'):
        builder.add_conditional_edges(node, route)
    return builder.compile(checkpointer=saver)


def _error(message, thread_id):
    return AgentResponse(intent=AgentIntent.UNSUPPORTED, status='error', answer=message, threadId=thread_id,
        metadata={'graphVersion': 'v3', 'executionStatus': 'failed'})


def _waiting_response(run, thread_id, *, rejection=None):
    pending = run['pending']
    meta = {'graphVersion': 'v3', 'runId': run['id'], 'interruptId': pending['id'], 'pendingKind': pending['kind'],
        'missingFields': pending['fields'], 'events': run['events'], 'facts': run['facts'], 'stepResults': run['outputs']}
    if pending['kind'] == 'approval':
        meta['pendingAction'] = pending['payload']
        goal_id = str(pending.get('actionId') or '').split(':', 1)[0] or None
        primary_goal = _goal(run, goal_id) if goal_id else {}
        duration_source = (primary_goal.get('schedule') or {}).get('duration_source')
        actions = [_public_approval_action(
            pending['payload'], goal_id=goal_id, duration_source=duration_source,
        )]
        actions.extend(_public_approval_action(item['approval'], goal_id=item['goalId'],
            target_from_goal=item['targetFromGoal']) for item in pending.get('batch', []))
        meta['actions'] = actions
        before = pending.get('before') or {}
        title = pending['payload']['args'].get('title') or (before.get('target') or {}).get('title')
        before_target = (before.get('target') or {}) if isinstance(before, dict) else {}
        lines = [
            _approval_line(
                action,
                fallback_title=title,
                before=before_target if index == 0 else None,
            )
            for index, action in enumerate(actions)
        ]
        answer = ('다음 변경을 한 번에 승인하시겠어요?' if len(lines) > 1
                  else '다음 변경을 승인하시겠어요?') + '\n' + '\n'.join(lines)
        status = 'awaiting_approval'
    elif pending['kind'] == 'selection':
        meta['selectionType'] = 'todo' if all(c['value'].get('type') in ('TODO', 'PERSONAL_TODO') for c in pending['candidates']) else 'notice'
        public_candidates = [project_candidate(c['value'], i + 1) for i, c in enumerate(pending['candidates'])]
        meta['candidates'] = public_candidates
        meta['allowRequery'] = True
        answer = '대상을 선택해 주세요.\n' + '\n'.join(
            f"{candidate['choice']}. {visible_summary({key: value for key, value in candidate.items() if key != 'choice'})}"
            for candidate in public_candidates
        )
        status = 'needs_input'
    else:
        meta['inputSchema'] = {'type': 'fields', 'fields': [{'name': key, 'label': FIELD_LABELS.get(key, key), 'type': 'number' if key == 'duration' else 'text', 'required': True} for key in pending['fields']]}
        answer = '다음 정보가 필요합니다: ' + ', '.join(FIELD_LABELS.get(key, key) for key in pending['fields'])
        status = 'needs_input'
    public_feedback = public_input_feedback(pending.get('fields', []), run.get('feedback'))
    if public_feedback:
        answer += '\n' + public_feedback
    if rejection:
        meta['inputRejected'] = True
        answer = rejection + '\n\n' + answer
    return AgentResponse(intent=AgentIntent.COMPOSITE_READ, answer=answer, status=status, threadId=thread_id,
        pendingQuestion=answer, metadata=meta)


async def run_agent_v3(question, cookie, client, *, planner=None, checkpointer=None,
    journal=None, owner=None, thread_id=None, resume=None, history=None, now=None, message_id=None, message_sink=None):
    if planner is None:
        return _error('v3 모델이 설정되지 않았습니다.', thread_id)
    active_thread = thread_id or uuid.uuid4().hex
    principal = owner or owner_key_from_cookie(cookie)
    saver = checkpointer if checkpointer is not None else DEFAULT_CHECKPOINTER
    key = f'{id(saver)}:{principal}:{active_thread}'
    lock = _LOCKS.setdefault(key, asyncio.Lock())
    async with lock:
        graph = build_graph_v3(client, cookie, planner=planner, checkpointer=saver, journal=journal, owner=principal, thread_id=active_thread)
        config = {'configurable': {'thread_id': 'v3:' + hashlib.sha256(key.encode()).hexdigest()}, 'recursion_limit': 100}
        if resume is not None:
            snapshot = await graph.aget_state(config)
            run = snapshot.values.get('run', {})
            pending = run.get('pending')
            if not pending or not snapshot.next:
                return _error('만료되었거나 이미 처리한 입력입니다. 자동 재실행하지 않았습니다.', active_thread)
            if not isinstance(resume, dict) or resume.get('interruptId') != pending['id']:
                # Only return this authenticated owner/thread's checkpoint. The
                # supplied token is never used to locate or approve any action.
                return _waiting_response(run, active_thread,
                    rejection='현재 입력 요청과 일치하지 않아 적용하지 않았습니다. 아래의 현재 요청에 답해 주세요.')
            graph_input = Command(resume=resume)
        else:
            snapshot = await graph.aget_state(config)
            if snapshot.next:
                run = snapshot.values.get('run', {})
                if run.get('pending'):
                    return _waiting_response(run, active_thread,
                        rejection='새 질문은 시작하지 않았습니다. 진행 중인 요청에 답하거나 취소해 주세요.')
                return _error('진행 중인 요청에 답하거나 취소한 뒤 새 질문을 보내 주세요.', active_thread)
            graph_input = {'run': _new_run(question, now or datetime.now(SEOUL), history)}
        try:
            output = await graph.ainvoke(graph_input, config=config)
            run = output['run']
            return _waiting_response(run, active_thread) if run.get('pending') else result_response(run, active_thread)
        except Exception as exc:
            return _error(f'실행이 중단되었습니다 ({type(exc).__name__}). 저장 작업은 자동 재시도하지 않습니다.', active_thread)


__all__ = ['build_graph_v3', 'run_agent_v3']
