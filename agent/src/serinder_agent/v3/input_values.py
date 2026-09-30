"""Normalize human-entered slot values before strict action validation."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Any


_DURATION_HELP = '소요 시간을 30분 또는 1시간처럼 입력해 주세요.'


class InputValueError(ValueError):
    """A validation error whose message is safe to show to the user."""


def normalize_duration_minutes(value: Any) -> int:
    if isinstance(value, bool):
        raise InputValueError(_DURATION_HELP)
    if type(value) is int:
        minutes = value
    elif isinstance(value, str):
        compact = re.sub(r'\s+', '', value)
        minute_match = re.fullmatch(r'(\d+)(?:분)?', compact)
        hour_match = re.fullmatch(r'(\d+(?:\.\d+)?)시간(?:(\d+)분)?', compact)
        try:
            if minute_match:
                minutes = int(minute_match.group(1))
            elif hour_match:
                hours = Decimal(hour_match.group(1))
                total = hours * 60 + Decimal(hour_match.group(2) or 0)
                if total != total.to_integral_value():
                    raise InputValueError(_DURATION_HELP)
                minutes = int(total)
            else:
                raise InputValueError(_DURATION_HELP)
        except (InvalidOperation, ValueError) as exc:
            if isinstance(exc, InputValueError):
                raise
            raise InputValueError(_DURATION_HELP) from exc
    else:
        raise InputValueError(_DURATION_HELP)
    if not 30 <= minutes <= 1440:
        raise InputValueError(_DURATION_HELP)
    return minutes


def normalize_fields(fields: dict[str, Any]) -> dict[str, Any]:
    normalized = deepcopy(fields)
    if 'duration' in normalized:
        normalized['duration'] = normalize_duration_minutes(normalized['duration'])
    return normalized


def normalize_model_input(value: Any) -> Any:
    """Normalize model-returned duration leaves before strict schema parsing."""
    normalized = deepcopy(value)
    if hasattr(normalized, 'model_dump'):
        return normalized
    if isinstance(normalized, list):
        return [normalize_model_input(item) for item in normalized]
    if not isinstance(normalized, dict):
        return normalized
    for key, item in list(normalized.items()):
        if key == 'duration' and item is not None:
            normalized[key] = normalize_duration_minutes(item)
        else:
            normalized[key] = normalize_model_input(item)
    action = normalized.get('action')
    if not isinstance(action, dict) and {'kind', 'goal_id'} <= set(normalized):
        action = normalized
    if isinstance(action, dict) and action.get('kind') in {
            'place_schedule', 'move_schedule', 'resize_schedule'}:
        validate_schedule_grid(start=action.get('start'), duration=action.get('duration'))
    return normalized


def validate_schedule_grid(*, start: Any = None, duration: int | None = None) -> None:
    message = '일정 시작과 소요 시간은 30분 단위로 입력해 주세요.'
    if duration is not None and duration % 30:
        raise InputValueError(message)
    if start is None:
        return
    # Typed DateSpec/reference objects are resolved by the compiler before the
    # final grid check. Do not reinterpret those structured values here.
    if isinstance(start, dict):
        return
    try:
        point = datetime.fromisoformat(start.replace('Z', '+00:00'))
    except (AttributeError, ValueError) as exc:
        raise InputValueError('시작 시각을 날짜와 시간이 포함된 형식으로 입력해 주세요.') from exc
    if point.minute not in {0, 30} or point.second or point.microsecond:
        raise InputValueError(message)


def public_input_feedback(fields: list[str], feedback: str | None) -> str | None:
    if not feedback:
        return None
    if 'duration' in fields:
        return _DURATION_HELP
    if 'start' in fields and '30분' in feedback:
        return '일정 시작과 소요 시간은 30분 단위로 입력해 주세요.'
    return '입력 형식을 확인한 뒤 다시 입력해 주세요.'


__all__ = [
    'InputValueError', 'normalize_duration_minutes', 'normalize_fields',
    'normalize_model_input', 'public_input_feedback', 'validate_schedule_grid',
]
