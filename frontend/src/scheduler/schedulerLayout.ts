export const SCHEDULER_START_MINUTES = 8 * 60;
export const SCHEDULER_END_MINUTES = 24 * 60;
export const SCHEDULER_SLOT_MINUTES = 30;
export const SCHEDULER_DEFAULT_DURATION = 60;

export interface PlannedRange {
  plannedStartAt: string;
  plannedEndAt: string;
}

export function snapMinutes(minutes: number) {
  const snapped = Math.round(minutes / SCHEDULER_SLOT_MINUTES) * SCHEDULER_SLOT_MINUTES;
  return Math.max(
    SCHEDULER_START_MINUTES,
    Math.min(SCHEDULER_END_MINUTES - SCHEDULER_SLOT_MINUTES, snapped),
  );
}

export function planStartFromPointer(pointerMinutes: number, grabOffsetMinutes: number,
  durationMinutes = SCHEDULER_DEFAULT_DURATION) {
  const duration = Math.max(SCHEDULER_SLOT_MINUTES,
    Math.round(durationMinutes / SCHEDULER_SLOT_MINUTES) * SCHEDULER_SLOT_MINUTES);
  const snapped = Math.round((pointerMinutes - grabOffsetMinutes) / SCHEDULER_SLOT_MINUTES)
    * SCHEDULER_SLOT_MINUTES;
  return Math.max(SCHEDULER_START_MINUTES, Math.min(SCHEDULER_END_MINUTES - duration, snapped));
}

export function buildPlan(dateKey: string, startMinutes: number,
  durationMinutes = SCHEDULER_DEFAULT_DURATION): PlannedRange {
  const duration = Math.max(SCHEDULER_SLOT_MINUTES,
    Math.round(durationMinutes / SCHEDULER_SLOT_MINUTES) * SCHEDULER_SLOT_MINUTES);
  const start = planStartFromPointer(startMinutes, 0, duration);
  const end = start + duration;
  return {
    plannedStartAt: seoulInstant(dateKey, start),
    plannedEndAt: seoulInstant(dateKey, end),
  };
}

export function minutesFromPlannedInstant(value: string) {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(new Date(value));
  const number = (type: string) => Number(parts.find((part) => part.type === type)?.value ?? 0);
  return number('hour') * 60 + number('minute');
}

export function plannedMinutesRange(startValue: string, endValue: string) {
  const start = minutesFromPlannedInstant(startValue);
  const duration = Math.round((Date.parse(endValue) - Date.parse(startValue)) / 60_000);
  return { start, end: start + duration, duration };
}

export function ddayLabel(deadlineDate: string, todayDate: string) {
  const days = Math.round((Date.parse(`${deadlineDate}T00:00:00Z`)
    - Date.parse(`${todayDate}T00:00:00Z`)) / 86_400_000);
  if (days === 0) return 'D-DAY';
  return days > 0 ? `D-${days}` : `D+${Math.abs(days)}`;
}

export interface OverlapInput { id: string; start: number; end: number }
export interface OverlapLayout { lane: number; laneCount: number }

export function layoutOverlaps(items: OverlapInput[]) {
  const sorted = [...items].sort((a, b) => a.start - b.start || a.end - b.end);
  const result = new Map<string, OverlapLayout>();
  let cluster: OverlapInput[] = [];
  let clusterEnd = -1;

  const commit = () => {
    if (!cluster.length) return;
    const laneEnds: number[] = [];
    const lanes = new Map<string, number>();
    for (const item of cluster) {
      let lane = laneEnds.findIndex((end) => end <= item.start);
      if (lane < 0) lane = laneEnds.length;
      laneEnds[lane] = item.end;
      lanes.set(item.id, lane);
    }
    const laneCount = laneEnds.length;
    for (const item of cluster) result.set(item.id, { lane: lanes.get(item.id) ?? 0, laneCount });
    cluster = [];
  };

  for (const item of sorted) {
    if (cluster.length && item.start >= clusterEnd) commit();
    cluster.push(item);
    clusterEnd = Math.max(clusterEnd, item.end);
  }
  commit();
  return result;
}

function seoulInstant(dateKey: string, minutes: number) {
  const hour = Math.floor(minutes / 60);
  const minute = minutes % 60;
  return new Date(`${dateKey}T${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}:00+09:00`)
    .toISOString();
}
