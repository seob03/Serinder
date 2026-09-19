"""Public selection contracts shared by graph responses, UI, and evaluators.

Private backend IDs and graph references deliberately never enter the projection.
"""
from __future__ import annotations

from datetime import datetime

from ..date_range import SEOUL


_PUBLIC_FIELDS = (
    'title', 'courseName', 'scheduledDate', 'startsAt', 'endsAt',
    'completed', 'inLibrary', 'location', 'publishedAt',
)


def _course(value: dict):
    return value.get('courseName') or value.get('subject') or value.get('course')


def _location(value: dict):
    if value.get('location') is not None:
        return value['location']
    if value.get('inLibrary') is True:
        return '보관함'
    if value.get('scheduledDate') or value.get('startsAt'):
        return '시간표'
    return None


def _visible_datetime(value: object) -> str | None:
    """Normalize candidate timestamps to the timezone and precision shown in UI."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=SEOUL)
    return parsed.astimezone(SEOUL).isoformat(timespec='minutes')


def project_candidate(value: dict, choice: int) -> dict:
    """Return only fields a person can use to distinguish displayed choices."""
    projected = {'choice': choice, 'title': value.get('title')}
    starts_at = _visible_datetime(value.get('startsAt'))
    normalized = {
        'courseName': _course(value),
        'location': _location(value),
        'scheduledDate': value.get('scheduledDate') or (starts_at[:10] if starts_at else None),
        'startsAt': starts_at,
        'endsAt': _visible_datetime(value.get('endsAt')),
        'publishedAt': _visible_datetime(value.get('publishedAt')),
    }
    for key in _PUBLIC_FIELDS[1:]:
        field_value = normalized[key] if key in normalized else value.get(key)
        if field_value is not None:
            projected[key] = field_value
    return projected


def candidate_match(candidate: dict, row: dict) -> bool:
    """Match a displayed candidate to a row using only its public projection."""
    if not isinstance(candidate, dict) or not candidate.get('title') or not isinstance(row, dict):
        return False
    public_row = project_candidate(row, candidate.get('choice', 0))
    comparable = [key for key in _PUBLIC_FIELDS if key in candidate]
    return bool(comparable) and all(candidate.get(key) == public_row.get(key) for key in comparable)


def reusable_confirmation(run: dict, store, goal_id: str, refs: list[str]) -> str | None:
    """Return a still-valid confirmed ref when every candidate has one kind."""
    entries = store.snapshot()
    kinds = {entries[ref]['kind'] for ref in refs}
    if len(kinds) != 1:
        return None
    kind = next(iter(kinds))
    confirmed = run.get('confirmed_selections', {}).get(goal_id, {}).get(kind)
    if confirmed in refs and confirmed not in run.get('invalidated_refs', []):
        return confirmed
    return None
