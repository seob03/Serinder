"""Evidence-gated goal progression owned by the engine, not the model."""
from __future__ import annotations

from datetime import date, datetime

from ..date_resolution import resolve_date_spec
from .models import Goal


_TOOLS = {
    'notices': {'academic_list', 'academic_search'},
    'notice_detail': {'academic_detail'},
    'todos': {'todo_resolve'},
    'planner': {'planner_query'},
    'deadlines': {'deadline_summary'},
    'schedule': {'schedule_analysis'},
    'course': {'course_context'},
    'sync': {'sync_status'},
}

_QUERY_KEYS = {
    'notices': 'query',
    'todos': 'query',
    'planner': 'todoQuery',
    'course': 'courseName',
}


def _is_date(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        (datetime.fromisoformat(value.replace('Z', '+00:00')) if 'T' in value else date.fromisoformat(value))
        return True
    except ValueError:
        return False


def _notice_ids(run: dict, proof: dict, invalidated: set[str]) -> set[str]:
    facts = run.get('facts', {})
    identifiers = set()
    for ref in proof.get('refs', []):
        entry = facts.get(ref)
        if (not entry or entry.get('kind') != 'notice'
                or _has_invalidated_provenance(facts, ref, invalidated)):
            continue
        value = entry.get('value')
        if isinstance(value, dict) and isinstance(value.get('id'), str):
            identifiers.add(value['id'])
    return identifiers


def _dependency_ids(run: dict, goal_id: str) -> set[str]:
    goals = {goal['id']: goal for goal in run.get('goals', [])}
    dependencies, pending = set(), list((goals.get(goal_id) or {}).get('depends_on', []))
    while pending:
        identifier = pending.pop()
        if identifier in dependencies:
            continue
        dependencies.add(identifier)
        pending.extend((goals.get(identifier) or {}).get('depends_on', []))
    return dependencies


def _matches_query(requirement, proof: dict, run: dict) -> bool:
    if requirement.query is None:
        return True
    expected = requirement.query.strip()
    if requirement.evidence == 'notice_detail':
        invalidated = set(run.get('invalidated_refs', []))
        notice_id = str((proof.get('input') or {}).get('noticeId', '')).strip()
        if not notice_id or notice_id not in _notice_ids(run, proof, invalidated):
            return False
        allowed_goals = _dependency_ids(run, proof.get('goal_id')) | {proof.get('goal_id')}
        return any(
            read_ref not in invalidated
            and candidate.get('goal_id') in allowed_goals
            and candidate.get('tool') == 'academic_search'
            and str((candidate.get('input') or {}).get('query', '')).strip() == expected
            and notice_id in _notice_ids(run, candidate, invalidated)
            for read_ref, candidate in run.get('read_proofs', {}).items()
        )
    key = _QUERY_KEYS.get(requirement.evidence)
    return key is not None and str((proof.get('input') or {}).get(key, '')).strip() == expected


def _matches_scope(requirement, proof: dict, run: dict) -> bool:
    if proof.get('tool') not in _TOOLS[requirement.evidence]:
        return False
    actual = proof.get('input') or {}
    if not _matches_query(requirement, proof, run):
        return False
    if requirement.period is not None:
        expected = resolve_date_spec(requirement.period, datetime.fromisoformat(run['now']))
        keys = ('dateFrom', 'dateTo') if requirement.evidence == 'notices' else ('from', 'to')
        if actual.get(keys[0]) != expected['from'] or actual.get(keys[1]) != expected['to']:
            return False
    return True


def _has_invalidated_provenance(facts: dict, ref: str, invalidated: set[str]) -> bool:
    seen = set()
    while ref in facts and ref not in seen:
        if ref in invalidated:
            return True
        seen.add(ref)
        ref = facts[ref].get('source')
    return ref in invalidated


def _scoped_fact_refs(run: dict, proof: dict, invalidated: set[str]) -> dict[str, list[str]]:
    scoped = set(proof.get('refs', []))
    action_id = proof.get('action_id')
    all_facts = run.get('facts', {})
    found: dict[str, list[str]] = {}
    for ref, entry in all_facts.items():
        if _has_invalidated_provenance(all_facts, ref, invalidated):
            continue
        if ref not in scoped and entry.get('source') not in scoped and entry.get('source') != action_id:
            continue
        kind = 'date' if entry.get('kind') == 'scalar' and _is_date(entry.get('value')) else entry.get('kind')
        found.setdefault(kind, []).append(ref)
        if (entry.get('kind') == 'todo' and isinstance(entry.get('value'), dict)
                and _is_date(entry['value'].get('dueAt'))):
            found.setdefault('date', []).append(ref)
        if (entry.get('kind') == 'slot' and isinstance(entry.get('value'), dict)
                and (_is_date(entry['value'].get('date')) or _is_date(entry['value'].get('start')))):
            found.setdefault('date', []).append(ref)
    return found


def verified_read_evidence(run: dict, goal_id: str) -> list[str] | None:
    """Return proof refs only when the typed goal requirement is fully met."""
    goal = Goal.model_validate(next(goal for goal in run['goals'] if goal['id'] == goal_id))
    if goal.kind != 'read' or goal.completion is None or goal_id in run.get('done', []):
        return None
    invalidated = set(run.get('invalidated_refs', []))
    for read_ref, proof in reversed(list(run.get('read_proofs', {}).items())):
        if proof.get('goal_id') != goal_id or read_ref in invalidated:
            continue
        if not _matches_scope(goal.completion, proof, run):
            continue
        facts = _scoped_fact_refs(run, proof, invalidated)
        if any(not facts.get(kind) for kind in goal.completion.required):
            continue
        return [read_ref, *[ref for kind in goal.completion.required for ref in facts[kind]]]
    return None
