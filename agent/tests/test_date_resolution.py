from datetime import datetime

import pytest

from serinder_agent.date_resolution import DateResolutionError, resolve_date_spec


NOW = datetime.fromisoformat("2026-09-05T14:30:00+09:00")


def test_relative_day_spec_is_resolved_locally_to_iso_date():
    resolved = resolve_date_spec({"kind": "relative_day", "dayOffset": 1}, now=NOW)

    assert resolved["date"] == "2026-09-06"
    assert resolved["from"].startswith("2026-09-06T00:00:00+09:00")
    assert resolved["to"].startswith("2026-09-06T23:59:59")


def test_relative_weekday_spec_uses_monday_as_week_anchor():
    resolved = resolve_date_spec(
        {"kind": "relative_weekday", "weekOffset": 1, "weekday": 4},
        now=NOW,
    )

    assert resolved["date"] == "2026-09-11"


def test_week_spec_returns_inclusive_week_boundaries():
    resolved = resolve_date_spec({"kind": "week", "weekOffset": 0}, now=NOW)

    assert resolved["from"].startswith("2026-08-31T00:00:00+09:00")
    assert resolved["to"].startswith("2026-09-06T23:59:59")


def test_invalid_explicit_date_is_rejected_instead_of_normalized():
    with pytest.raises(DateResolutionError):
        resolve_date_spec({"kind": "explicit", "year": 2026, "month": 2, "day": 31}, now=NOW)


def test_explicit_date_and_time_produce_todo_and_start_slots():
    resolved = resolve_date_spec(
        {"kind": "explicit", "year": 2026, "month": 9, "day": 7, "time": "10:30"},
        now=NOW,
    )

    assert resolved["date"] == "2026-09-07"
    assert resolved["start"] == "2026-09-07T10:30:00+09:00"


def test_zero_second_model_time_is_normalized_to_minute_precision():
    resolved = resolve_date_spec(
        {"kind": "explicit", "date": "2026-09-07", "time": "09:00:00"},
        now=NOW,
    )

    assert resolved["start"] == "2026-09-07T09:00:00+09:00"
