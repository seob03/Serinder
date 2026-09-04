"""자연어 기간을 서울 시간대의 planner 조회 범위로 변환.

라우터와 HITL 입력이 ``이번 주``처럼 짧은 표현을 사용해도 백엔드에는 항상
시작일 00:00부터 종료일 23:59:59까지의 timezone-aware 범위를 전달한다.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .models import PlannerRange


SEOUL = ZoneInfo("Asia/Seoul")


def _as_seoul(now: datetime | None) -> datetime:
    """기준 시각을 Asia/Seoul aware datetime으로 통일한다."""

    if now is None:
        return datetime.now(SEOUL)
    if now.tzinfo is None or now.utcoffset() is None:
        return now.replace(tzinfo=SEOUL)
    return now.astimezone(SEOUL)


def _day_range(day: date) -> PlannerRange:
    """하루 전체를 포함하는 planner 범위를 만든다."""

    return PlannerRange(
        start=datetime.combine(day, time.min, tzinfo=SEOUL),
        end=datetime.combine(day, time.max, tzinfo=SEOUL),
    )


def _week_range(day: date) -> PlannerRange:
    """주어진 날짜가 속한 월요일부터 일요일까지의 범위를 만든다."""

    monday = day - timedelta(days=day.weekday())
    return PlannerRange(
        start=datetime.combine(monday, time.min, tzinfo=SEOUL),
        end=datetime.combine(monday + timedelta(days=6), time.max, tzinfo=SEOUL),
    )


def resolve_planner_range(question: str, now: datetime | None = None) -> PlannerRange:
    """오늘·내일·이번 주 등 상대 표현을 inclusive 서울 범위로 해석한다."""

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
