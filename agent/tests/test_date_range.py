from datetime import datetime
from zoneinfo import ZoneInfo

from serinder_agent.date_range import resolve_planner_range


SEOUL = ZoneInfo("Asia/Seoul")
NOW = datetime(2026, 9, 2, 10, 30, tzinfo=SEOUL)


def test_today_question_resolves_to_one_korean_calendar_day():
    result = resolve_planner_range("오늘 일정 보여줘", NOW)

    assert result.start.isoformat() == "2026-09-02T00:00:00+09:00"
    assert result.end.isoformat() == "2026-09-02T23:59:59.999999+09:00"


def test_tomorrow_question_resolves_to_tomorrows_calendar_day():
    result = resolve_planner_range("내일 시간표 보여줘", NOW)

    assert result.start.date().isoformat() == "2026-09-03"
    assert result.end.date().isoformat() == "2026-09-03"


def test_unspecified_question_defaults_to_current_week():
    result = resolve_planner_range("시간표와 Todo 확인해줘", NOW)

    assert result.start.date().isoformat() == "2026-08-31"
    assert result.end.date().isoformat() == "2026-09-06"


def test_explicit_korean_date_range_is_not_snapped_to_current_week():
    result = resolve_planner_range("9월 1일부터 9월 7일까지 과제 일정", NOW)

    assert result.start.date().isoformat() == "2026-09-01"
    assert result.end.date().isoformat() == "2026-09-07"


def test_explicit_korean_date_range_supports_longer_than_one_week():
    result = resolve_planner_range("9월 1일부터 9월 12일까지 일정", NOW)

    assert result.start.date().isoformat() == "2026-09-01"
    assert result.end.date().isoformat() == "2026-09-12"
