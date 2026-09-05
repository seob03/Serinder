"""자연어 기간을 서울 시간대의 planner 조회 범위로 변환.

라우터와 HITL 입력이 ``이번 주``처럼 짧은 표현을 사용해도 백엔드에는 항상
시작일 00:00부터 종료일 23:59:59까지의 timezone-aware 범위를 전달한다.
"""

import re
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


_KOREAN_DATE_RANGE_PATTERN = re.compile(
    r"(?:(?P<start_year>20\d{2})\s*년\s*)?"
    r"(?P<start_month>\d{1,2})\s*월\s*(?P<start_day>\d{1,2})\s*일?\s*"
    r"(?:부터|~|～|−|–|-|~)\s*"
    r"(?:(?P<end_year>20\d{2})\s*년\s*)?"
    r"(?P<end_month>\d{1,2})\s*월\s*(?P<end_day>\d{1,2})\s*일?"
    r"(?:까지)?",
    flags=re.IGNORECASE,
)
_ISO_DATE_RANGE_PATTERN = re.compile(
    r"(?P<start>20\d{2}[-/.]\d{1,2}[-/.]\d{1,2})\s*"
    r"(?:부터|~|～|−|–|-)\s*"
    r"(?P<end>20\d{2}[-/.]\d{1,2}[-/.]\d{1,2})(?:까지)?",
    flags=re.IGNORECASE,
)
_SINGLE_KOREAN_DATE_PATTERN = re.compile(
    r"(?:(?P<year>20\d{2})\s*년\s*)?"
    r"(?P<month>\d{1,2})\s*월\s*(?P<day>\d{1,2})\s*일?",
)
_SINGLE_ISO_DATE_PATTERN = re.compile(r"(?P<date>20\d{2}[-/.]\d{1,2}[-/.]\d{1,2})")


def _parse_iso_date(value: str) -> date:
    """ISO·슬래시 날짜 한 개를 date로 변환한다."""

    year, month, day = (int(part) for part in re.split(r"[-/.]", value))
    return date(year, month, day)


def _explicit_planner_range(text: str, current: date) -> PlannerRange | None:
    """질문에 적힌 명시 날짜 범위를 inclusive planner 범위로 변환한다."""

    iso_match = _ISO_DATE_RANGE_PATTERN.search(text)
    if iso_match:
        try:
            return _range_from_dates(
                _parse_iso_date(iso_match.group("start")),
                _parse_iso_date(iso_match.group("end")),
            )
        except ValueError:
            return None

    korean_match = _KOREAN_DATE_RANGE_PATTERN.search(text)
    if korean_match:
        try:
            start = date(
                int(korean_match.group("start_year") or current.year),
                int(korean_match.group("start_month")),
                int(korean_match.group("start_day")),
            )
            end = date(
                int(korean_match.group("end_year") or start.year),
                int(korean_match.group("end_month")),
                int(korean_match.group("end_day")),
            )
            if korean_match.group("end_year") is None and end < start:
                end = end.replace(year=start.year + 1)
            return _range_from_dates(start, end)
        except ValueError:
            return None

    # A single explicit date is useful for questions such as "9월 4일 일정".
    iso_single = _SINGLE_ISO_DATE_PATTERN.search(text)
    if iso_single:
        try:
            return _day_range(_parse_iso_date(iso_single.group("date")))
        except ValueError:
            return None
    korean_single = _SINGLE_KOREAN_DATE_PATTERN.search(text)
    if korean_single:
        try:
            return _day_range(
                date(
                    int(korean_single.group("year") or current.year),
                    int(korean_single.group("month")),
                    int(korean_single.group("day")),
                )
            )
        except ValueError:
            return None
    return None


def _range_from_dates(start: date, end: date) -> PlannerRange:
    """두 날짜를 시작일 00시·종료일 23:59:59 범위로 만든다."""

    if end < start:
        raise ValueError("planner range end must not be before start")
    return PlannerRange(
        start=datetime.combine(start, time.min, tzinfo=SEOUL),
        end=datetime.combine(end, time.max, tzinfo=SEOUL),
    )


def resolve_planner_range(question: str, now: datetime | None = None) -> PlannerRange:
    """명시 날짜와 오늘·내일·이번 주 표현을 inclusive 서울 범위로 해석한다."""

    text = question.strip().lower()
    current = _as_seoul(now)

    explicit = _explicit_planner_range(text, current.date())
    if explicit is not None:
        return explicit

    if "내일" in text:
        return _day_range(current.date() + timedelta(days=1))
    if "오늘" in text:
        return _day_range(current.date())
    if "다음 주" in text or "다음주" in text:
        return _week_range(current.date() + timedelta(days=7))
    if any(value in text for value in ("지난 주", "지난주", "저번 주", "저번주")):
        return _week_range(current.date() - timedelta(days=7))
    return _week_range(current.date())
