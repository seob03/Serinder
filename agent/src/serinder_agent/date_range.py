"""Natural-language date range resolution for planner queries."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .models import PlannerRange


SEOUL = ZoneInfo("Asia/Seoul")


def _as_seoul(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(SEOUL)
    if now.tzinfo is None or now.utcoffset() is None:
        return now.replace(tzinfo=SEOUL)
    return now.astimezone(SEOUL)


def _day_range(day: date) -> PlannerRange:
    return PlannerRange(
        start=datetime.combine(day, time.min, tzinfo=SEOUL),
        end=datetime.combine(day, time.max, tzinfo=SEOUL),
    )


def _week_range(day: date) -> PlannerRange:
    monday = day - timedelta(days=day.weekday())
    return PlannerRange(
        start=datetime.combine(monday, time.min, tzinfo=SEOUL),
        end=datetime.combine(monday + timedelta(days=6), time.max, tzinfo=SEOUL),
    )


def resolve_planner_range(question: str, now: datetime | None = None) -> PlannerRange:
    """Resolve a day or relative Korean week to an inclusive Seoul range."""

    text = question.strip().lower()
    current = _as_seoul(now)

    if "내일" in text:
        return _day_range(current.date() + timedelta(days=1))
    if "오늘" in text:
        return _day_range(current.date())
    if "다음 주" in text or "다음주" in text:
        return _week_range(current.date() + timedelta(days=7))
    if any(value in text for value in ("지난 주", "지난주", "저번 주", "저번주")):
        return _week_range(current.date() - timedelta(days=7))
    return _week_range(current.date())
