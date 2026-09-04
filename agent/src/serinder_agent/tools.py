"""공개 도구 factory의 날짜·시간표 분석 보완 facade.

실제 LangChain closure는 ``tools_impl.py``에서 만들고, 여기서는 날짜 입력을
HTML date와 ISO datetime 모두로 받고 30분 격자 빈 시간·충돌을 계산하도록
구현 모듈의 helper를 교체한다.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from . import tools_impl as _impl
from .tools_impl import AgentTools


SEOUL = ZoneInfo("Asia/Seoul")


def _parse_range_bound(value: str, timezone: ZoneInfo, *, end_of_day: bool) -> datetime:
    """라우터 ISO 값과 HTML date 값을 timezone-aware 경계로 변환한다."""

    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=timezone)
    if end_of_day and parsed.time() == time.min:
        parsed = parsed.replace(hour=23, minute=59, second=59, microsecond=999999)
    return parsed


def _planner_range(question: str, from_date: str | None, to_date: str | None):
    """명시 기간을 우선 사용하고 없으면 자연어 기간 resolver를 호출한다."""

    if from_date and to_date:
        from .models import PlannerRange

        return PlannerRange(
            start=_parse_range_bound(from_date, SEOUL, end_of_day=False),
            end=_parse_range_bound(to_date, SEOUL, end_of_day=True),
        )
    return _impl.resolve_planner_range(question or "이번 주")


def _analyze_schedule(
    planner_data: dict,
    from_date: str,
    to_date: str,
    working_hours: dict[str, str] | None,
    min_slot_minutes: int,
) -> dict:
    """일정 겹침과 업무 시간 내 30분 단위 빈 슬롯을 계산한다."""

    hours = working_hours or {"start": "08:00", "end": "24:00"}
    minimum = max(1, int(min_slot_minutes or 30))
    # 먼저 유효한 시작·종료 구간만 모아야 잘못된 일정 하나가 전체 분석을
    # 중단시키지 않는다.
    intervals: list[tuple[datetime, datetime, str | None]] = []
    for item in planner_data.get("scheduled", []) if isinstance(planner_data, dict) else []:
        start_value = item.get("startsAt")
        end_value = item.get("endsAt")
        if not start_value or not end_value:
            continue
        try:
            start = _aware_datetime(start_value)
            end = _aware_datetime(end_value)
        except (TypeError, ValueError):
            continue
        if end > start:
            intervals.append((start, end, str(item.get("id")) if item.get("id") else None))

    # 두 구간이 서로의 끝보다 앞서 시작하면 겹치는 것으로 본다.
    conflicts: list[dict] = []
    for index, (left_start, left_end, left_id) in enumerate(intervals):
        for right_start, right_end, right_id in intervals[index + 1:]:
            if left_start < right_end and right_start < left_end:
                conflicts.append({"items": [left_id, right_id]})

    start_day = _aware_datetime(from_date).date()
    end_day = _aware_datetime(to_date).date()
    # 날짜별로 busy 구간을 합쳐 cursor가 지나간 뒤 남은 시간을 격자로 나눈다.
    free_slots: list[dict] = []
    day = start_day
    while day <= end_day:
        day_start = _working_boundary(day, hours.get("start", "08:00"), end_of_day=False)
        day_end = _working_boundary(day, hours.get("end", "24:00"), end_of_day=True)
        busy = sorted(
            (max(start, day_start), min(end, day_end))
            for start, end, _ in intervals
            if start < day_end and end > day_start
        )
        cursor = day_start
        for busy_start, busy_end in busy:
            if busy_start > cursor:
                _append_slots(free_slots, cursor, busy_start, minimum)
            if busy_end > cursor:
                cursor = busy_end
        if cursor < day_end:
            _append_slots(free_slots, cursor, day_end, minimum)
        day += timedelta(days=1)

    return {
        "from": from_date,
        "to": to_date,
        "conflicts": conflicts,
        "freeSlots": free_slots,
        "minSlotMinutes": minimum,
        "workingHours": hours,
    }


def _aware_datetime(value: str | datetime) -> datetime:
    """분석에 사용하는 모든 시각을 서울 시간대 aware 값으로 통일한다."""

    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value)
        if len(text) == 10:
            parsed = datetime.combine(date.fromisoformat(text), time.min)
        else:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=SEOUL)
    return parsed.astimezone(SEOUL)


def _working_boundary(day: date, value: str, *, end_of_day: bool) -> datetime:
    """업무 시작·종료 문자열을 해당 날짜의 datetime 경계로 만든다."""

    text = str(value or ("24:00" if end_of_day else "08:00"))
    hour, minute = (int(part) for part in text.split(":", 1))
    if hour >= 24:
        return datetime.combine(day + timedelta(days=1), time.min, tzinfo=SEOUL)
    return datetime.combine(day, time(hour, minute), tzinfo=SEOUL)


def _append_slots(target: list[dict], start: datetime, end: datetime, minimum: int) -> None:
    """구간을 최소 단위만큼 반복해서 UI가 사용할 빈 슬롯으로 쪼갠다."""

    total = int((end - start).total_seconds() // 60)
    if total < minimum:
        return
    cursor = start
    while int((end - cursor).total_seconds() // 60) >= minimum:
        slot_end = cursor + timedelta(minutes=minimum)
        target.append({
            "date": cursor.date().isoformat(),
            "start": cursor.isoformat(),
            "end": slot_end.isoformat(),
            "durationMinutes": minimum,
        })
        cursor = slot_end


# The implementation module's closures resolve these globals at invocation time.
_impl._planner_range = _planner_range
_impl._analyze_schedule = _analyze_schedule
create_agent_tools = _impl.create_agent_tools

__all__ = ["AgentTools", "create_agent_tools"]
