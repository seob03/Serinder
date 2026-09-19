"""LLM 날짜 의미를 검증된 서울 시간대 ISO slot으로 변환.

이 모듈은 자연어를 직접 읽지 않는다. 라우터가 ``DateSpec``으로 구조화한
상대 오프셋·요일·명시 날짜만 받아 날짜 산술과 유효성 검사를 담당한다.
따라서 한국어 표현이 늘어나도 자연어 정규식 parser가 LLM 결과를 덮어쓰지
않고, 잘못된 날짜는 조용히 보정하지 않고 HITL로 되돌릴 수 있다.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from .date_range import SEOUL
from .models import DateSpec


class DateResolutionError(ValueError):
    """구조화된 날짜 의미를 달력 날짜로 확정할 수 없을 때 발생."""


def resolve_date_spec(spec: DateSpec | dict[str, Any], now: datetime | None = None) -> dict[str, str]:
    """DateSpec을 planner·Todo가 공통으로 사용할 canonical slot으로 변환.

    반환 값은 항상 유효한 날짜만 포함한다. 하루 단위 표현에는 ``date``,
    ``from``, ``to``를 함께 반환하고, 시간까지 있으면 서울 시간대 ``start``도
    추가한다. 기간 표현은 ``from``·``to``만 반환한다.
    """

    try:
        parsed = spec if isinstance(spec, DateSpec) else DateSpec.model_validate(spec)
    except Exception as exc:  # Pydantic 오류를 도메인 오류로 감싼다.
        raise DateResolutionError("invalid date specification") from exc

    current = _as_seoul(now).date()
    kind = parsed.kind
    if kind == "explicit":
        target = _resolve_explicit(parsed, current)
        result = _day_slots(target)
    elif kind == "relative_day":
        offset = _integer(parsed.day_offset, "dayOffset", default=0)
        result = _day_slots(current + timedelta(days=offset))
    elif kind == "relative_weekday":
        weekday = _integer(parsed.weekday, "weekday")
        if weekday < 0 or weekday > 6:
            raise DateResolutionError("weekday must be between 0 and 6")
        week_offset = _integer(parsed.week_offset, "weekOffset", default=0)
        monday = current - timedelta(days=current.weekday())
        result = _day_slots(monday + timedelta(days=week_offset * 7 + weekday))
    elif kind == "week":
        week_offset = _integer(parsed.week_offset, "weekOffset", default=0)
        monday = current - timedelta(days=current.weekday()) + timedelta(days=week_offset * 7)
        result = _range_slots(monday, monday + timedelta(days=6))
    elif kind == "range":
        start = _parse_iso_date(parsed.start_date, "startDate")
        end = _parse_iso_date(parsed.end_date, "endDate")
        if end < start:
            raise DateResolutionError("endDate must not be before startDate")
        result = _range_slots(start, end)
    else:  # Literal 검증 후에도 방어적으로 유지
        raise DateResolutionError(f"unsupported date kind: {kind}")

    if parsed.time:
        if "date" not in result:
            raise DateResolutionError("time requires a single target date")
        clock = _parse_time(parsed.time)
        start = datetime.combine(date.fromisoformat(result["date"]), clock, tzinfo=SEOUL)
        result["start"] = start.isoformat()
    return result


def _as_seoul(now: datetime | None) -> datetime:
    """기준 시각을 Asia/Seoul aware 값으로 통일."""

    if now is None:
        return datetime.now(SEOUL)
    if now.tzinfo is None or now.utcoffset() is None:
        return now.replace(tzinfo=SEOUL)
    return now.astimezone(SEOUL)


def _resolve_explicit(spec: DateSpec, current: date) -> date:
    """명시 날짜 문자열 또는 year/month/day 조합을 달력 날짜로 검증."""

    if spec.date:
        return _parse_iso_date(spec.date, "date")
    if spec.month is None or spec.day is None:
        raise DateResolutionError("explicit date requires month and day")
    year = spec.year or current.year
    try:
        return date(year, spec.month, spec.day)
    except ValueError as exc:
        raise DateResolutionError("invalid calendar date") from exc


def _parse_iso_date(value: str | None, field: str) -> date:
    """LLM이 반환한 ISO 날짜만 받아 암묵적인 날짜 보정을 차단."""

    if not value:
        raise DateResolutionError(f"{field} is required")
    text = str(value).strip()
    try:
        parsed = date.fromisoformat(text[:10])
    except ValueError as exc:
        raise DateResolutionError(f"{field} must be YYYY-MM-DD") from exc
    if parsed.isoformat() != text:
        # datetime이나 임의 문장을 날짜로 잘라 쓰지 않도록 엄격히 검사한다.
        raise DateResolutionError(f"{field} must be YYYY-MM-DD")
    return parsed


def _parse_time(value: str) -> time:
    """24시간제 HH:MM 시각을 검증."""

    text = str(value).strip()
    parts = text.split(":")
    if len(parts) == 3 and parts[2] == "00":
        parts = parts[:2]
    if len(parts) != 2:
        raise DateResolutionError("time must be HH:MM")
    try:
        hour, minute = int(parts[0]), int(parts[1])
        return time(hour, minute)
    except (TypeError, ValueError) as exc:
        raise DateResolutionError("invalid time") from exc


def _integer(value: int | None, field: str, *, default: int | None = None) -> int:
    """오프셋·요일 값을 정수로 확정."""

    if value is None:
        if default is not None:
            return default
        raise DateResolutionError(f"{field} is required")
    if isinstance(value, bool):
        raise DateResolutionError(f"{field} must be an integer")
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise DateResolutionError(f"{field} must be an integer") from exc


def _day_slots(target: date) -> dict[str, str]:
    """하루 날짜를 Todo와 planner 양쪽 slot으로 확장."""

    start = datetime.combine(target, time.min, tzinfo=SEOUL)
    end = datetime.combine(target, time.max, tzinfo=SEOUL)
    value = target.isoformat()
    return {"date": value, "dueDate": value, "from": start.isoformat(), "to": end.isoformat()}


def _range_slots(start: date, end: date) -> dict[str, str]:
    """inclusive 날짜 범위를 planner 경계로 확장."""

    return {
        "from": datetime.combine(start, time.min, tzinfo=SEOUL).isoformat(),
        "to": datetime.combine(end, time.max, tzinfo=SEOUL).isoformat(),
    }


__all__ = ["DateResolutionError", "resolve_date_spec"]
