"""Evidence-gated no-change and comparison outcomes; no writes or model calls.

Integration: successful read records must include engine-owned input (compiled
args), actionId (the FactStore source), goalId, tool, output and refs. Register
them with record_read_proof after ingestion. Never construct proofs from model
outcome fields. Validate conditions before approval AND immediately before write.
Only an explicit intent change may replace the original goal condition.

Notice/Todo matches are grounded semantic proposals, not code-proven equivalence.
We validate complete candidate coverage and provenance and label that limitation.
Unsupported comparisons fail closed instead of accepting two arbitrary lists.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime

from ..date_range import SEOUL
from .facts import FactStore
from .models import Goal


_READ_TOOLS = {'list_notices': 'academic_list', 'search_notices': 'academic_search',
               'read_notice': 'academic_detail', 'resolve_todo': 'todo_resolve',
               'list_planner': 'planner_query', 'summarize_deadlines': 'deadline_summary',
               'analyze_schedule': 'schedule_analysis', 'course_context': 'course_context',
               'sync_status': 'sync_status'}


def _goal(run, identifier):
    return Goal.model_validate(next(g for g in run['goals'] if g['id'] == identifier))


def _store(run):
    return FactStore(run['id'], run['facts'])


def _entry(run, ref):
    if ref in run.get('invalidated_refs', []):
        raise ValueError('invalidated outcome evidence')
    store = _store(run)
    store.resolve(ref)
    return store.snapshot()[ref]


def _successful(result):
    output = result.get('output')
    if (not isinstance(output, dict) or result.get('error') or output.get('error')
            or result.get('status', 'succeeded') not in {'succeeded', 'success', 'completed'}
            or output.get('status') in {'failed', 'error', 'unknown', 'partial'}):
        raise ValueError('successful read evidence required')


def record_read_proof(run, action, refs):
    """Register only the engine's successful read record, including actual args."""
    tool = _READ_TOOLS.get(action.kind)
    staged = {}
    for ref in refs:
        entry = _entry(run, ref)
        if entry['kind'] != 'read_result':
            continue
        result = next((r for r in reversed(run['results']) if r.get('goalId') == action.goal_id
                       and r.get('tool') == tool and ref in r.get('refs', [])
                       and r.get('actionId') == entry['source']), None)
        if result is None or not isinstance(result.get('input'), dict):
            raise ValueError('read record requires engine input and actionId')
        _successful(result)
        if entry['value'] != {'tool': tool, **result['output']}:
            raise ValueError('read record does not match registered evidence')
        staged[ref] = {'goal_id': action.goal_id, 'tool': tool, 'action_id': result['actionId'],
                       'input': deepcopy(result['input']), 'refs': list(result['refs'])}
    if not staged:
        raise ValueError('registered read_result evidence required')
    run.setdefault('read_proofs', {}).update(staged)


def _proof(run, ref, allowed_goals):
    entry = _entry(run, ref)
    proof = run.get('read_proofs', {}).get(ref)
    if entry['kind'] != 'read_result' or not proof or proof['goal_id'] not in allowed_goals:
        raise ValueError('scoped read proof required')
    result = next((r for r in reversed(run['results']) if ref in r.get('refs', [])
                   and r.get('actionId') == proof['action_id']), None)
    if (result is None or result.get('goalId') != proof['goal_id'] or result.get('tool') != proof['tool']
            or result.get('input') != proof['input'] or result.get('refs') != proof['refs']
            or entry['source'] != proof['action_id']):
        raise ValueError('read proof provenance mismatch')
    _successful(result)
    if entry['value'] != {'tool': proof['tool'], **result['output']}:
        raise ValueError('read evidence changed')
    return proof, entry['value']


def _lookup(run, goal):
    if goal.condition is None:
        raise ValueError('no-change requires an immutable conditional goal')
    query = goal.condition.query.strip()
    allowed = _scope(run, goal)
    result = next((r for r in reversed(run['results']) if r.get('goalId') in allowed
                   and r.get('tool') == 'todo_resolve' and r.get('input', {}).get('query', '').strip() == query), None)
    if result is None:
        raise ValueError('scoped same-query Todo lookup required')
    for ref in result.get('refs', []):
        if _entry(run, ref)['kind'] == 'read_result':
            proof, value = _proof(run, ref, allowed)
            candidates = value.get('candidates')
            if not isinstance(candidates, list) or any(not isinstance(item, dict) for item in candidates):
                raise ValueError('complete Todo candidate collection required')
            if not candidates and value.get('selectedTodo') is not None:
                raise ValueError('inconsistent empty lookup')
            return ref, proof, candidates
    raise ValueError('lookup has no registered result')


def no_change_summary(run, action):
    goal = _goal(run, action.goal_id)
    ref, _, candidates = _lookup(run, goal)
    if action.kind != 'no_change' or action.evidence.field is not None or action.evidence.ref != ref or candidates:
        raise ValueError('no-change requires the latest empty scoped Todo lookup')
    return f'“{goal.condition.query}”에 해당하는 기존 Todo가 없어 변경하지 않았습니다.'


def validate_mutation_condition(run, action):
    goal = _goal(run, action.goal_id)
    if goal.condition is None:
        return
    _, proof, candidates = _lookup(run, goal)
    target = getattr(action, 'target', None)
    if not candidates or target is None or target.field not in (None, 'id') or target.ref not in proof['refs']:
        raise ValueError('conditional mutation requires a target from its nonempty scoped lookup')
    if _entry(run, target.ref)['kind'] != 'todo':
        raise ValueError('conditional mutation target must be a registered Todo')


def _scope(run, goal):
    allowed, pending = set(), [goal.id]
    while pending:
        identifier = pending.pop()
        if identifier not in allowed:
            allowed.add(identifier)
            pending.extend(_goal(run, identifier).depends_on)
    return allowed


def _collection(run, reference, allowed, tools, kind):
    if reference.field is not None:
        raise ValueError('comparison requires whole result collections')
    proof, _ = _proof(run, reference.ref, allowed)
    if proof['tool'] not in tools:
        raise ValueError('wrong comparison source type')
    return {ref: _entry(run, ref)['value'] for ref in proof['refs'] if _entry(run, ref)['kind'] == kind}


def _date_value(run, reference, allowed):
    entry = _entry(run, reference.ref)
    if reference.field not in {'value', 'dueAt', 'start', 'end', 'date', 'startsAt', 'endsAt'}:
        raise ValueError('date comparison requires a temporal field')
    source = entry
    if entry['kind'] == 'scalar':
        source = _entry(run, entry['source'])
        if not entry.get('evidence') or source['kind'] != 'notice' or reference.field != 'value':
            raise ValueError('date scalar requires accepted notice evidence')
    elif entry['kind'] not in {'todo', 'slot'}:
        raise ValueError('date comparison requires Todo, slot or accepted date facts')
    elif reference.field == 'dueAt' and not entry['value'].get('deadlineKnown'):
        raise ValueError('unknown deadline cannot be compared')
    proved = False
    for ref, proof in run.get('read_proofs', {}).items():
        if proof['goal_id'] in allowed and source['source'] == proof['action_id']:
            _proof(run, ref, allowed)
            proved = True
    if not proved:
        raise ValueError('date evidence lacks scoped read provenance')
    value = _store(run).resolve(reference.ref, field=reference.field)
    if not isinstance(value, str):
        raise ValueError('known date value required')
    if len(value) == 10:
        parsed = date.fromisoformat(value)
    else:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.utcoffset() is None:
            raise ValueError('date-time requires timezone')
        parsed = parsed.astimezone(SEOUL)
    label = source['value'].get('title', reference.field)
    return parsed, f'{label} ({value})'


def _evidence_supports_operand(run, evidence, operand, allowed):
    for reference in evidence:
        if reference.ref == operand.ref and reference.field in (None, operand.field):
            return True
        if reference.field is not None:
            continue
        entry = _entry(run, reference.ref)
        if entry['kind'] != 'read_result':
            continue
        proof, _ = _proof(run, reference.ref, allowed)
        if operand.ref in proof['refs']:
            return True
    return False


def comparison_summary(run, action):
    goal = _goal(run, action.goal_id)
    if goal.kind != 'compare' or action.kind != 'answer' or action.comparison is None:
        raise ValueError('typed comparison required before completing a compare goal')
    comparison, allowed = action.comparison, _scope(run, goal)
    operands = [comparison.notices, comparison.todos] if comparison.kind == 'missing_todos' else [comparison.left, comparison.right]
    if any(not _evidence_supports_operand(run, action.evidence, ref, allowed) for ref in operands):
        raise ValueError('comparison operands must appear in answer evidence')
    if comparison.kind == 'date_order':
        left, left_label = _date_value(run, comparison.left, allowed)
        right, right_label = _date_value(run, comparison.right, allowed)
        if type(left) is not type(right):
            raise ValueError('mixed date precision cannot prove an ordering')
        relation = '같습니다' if left == right else '더 이릅니다' if left < right else '더 늦습니다'
        return f'{left_label}은(는) {right_label}보다 {relation}.'
    notices = _collection(run, comparison.notices, allowed, {'academic_list', 'academic_search', 'course_context'}, 'notice')
    todos = _collection(run, comparison.todos, allowed, {'deadline_summary', 'planner_query'}, 'todo')
    assigned = []
    for match in comparison.matches:
        if match.notice.field or match.todo.field or match.notice.ref not in notices or match.todo.ref not in todos:
            raise ValueError('semantic pairs must belong to both source candidate collections')
        assigned.append(match.notice.ref)
    for ref in comparison.unmatched:
        if ref.field or ref.ref not in notices:
            raise ValueError('unmatched notice must belong to the source collection')
        assigned.append(ref.ref)
    if len(assigned) != len(set(assigned)) or set(assigned) != set(notices):
        raise ValueError('every notice must be classified exactly once')
    prefix = '조회 범위의 공지·Todo 의미 대응 제안 기준: '
    if not comparison.unmatched:
        return prefix + ('누락된 Todo가 없습니다.' if notices else '비교할 공지가 없습니다.')
    return prefix + '누락된 Todo: ' + ', '.join(notices[ref.ref]['title'] for ref in comparison.unmatched)
