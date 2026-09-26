import type { CalendarItem } from '../api/calendar';
import { addDaysToDateKey, seoulDateKey } from '../dashboard/calendarDates';

export const CALENDAR_DRAG_TYPE = 'application/x-serinder-item';

export function calendarItemKey(item: CalendarItem) {
  return `${item.type}:${item.id}`;
}

export function moveTodoToDate(item: CalendarItem, date: string): { dueAt: string; endsAt: string | null } {
  if (item.allDay) {
    if (!item.endsAt) return { dueAt: date, endsAt: null };
    const daySpan = dateDistance(seoulDateKey(item.startsAt), seoulDateKey(item.endsAt));
    return { dueAt: date, endsAt: addDaysToDateKey(date, daySpan) };
  }

  const start = new Date(item.startsAt);
  const newStart = new Date(`${date}T${seoulClock(item.startsAt)}+09:00`);
  const duration = item.endsAt ? new Date(item.endsAt).getTime() - start.getTime() : null;
  return {
    dueAt: newStart.toISOString(),
    endsAt: duration === null ? null : new Date(newStart.getTime() + duration).toISOString(),
  };
}

export function displayOrderForDate(item: CalendarItem, date: string) {
  return item.displayOrderByDate?.[date] ?? item.displayOrder;
}

export function sortItemsForDate(items: CalendarItem[], date: string) {
  return [...items].sort((left, right) => displayOrderForDate(left, date) - displayOrderForDate(right, date)
    || left.startsAt.localeCompare(right.startsAt));
}

export type DropPlacement = 'before' | 'after';

export function reorderForDate(
  items: CalendarItem[], date: string, draggedKey: string, targetKey: string,
  placement: DropPlacement = 'before',
) {
  const ordered = sortItemsForDate(items, date);
  const from = ordered.findIndex((item) => calendarItemKey(item) === draggedKey);
  if (from < 0 || draggedKey === targetKey) return ordered;
  const [dragged] = ordered.splice(from, 1);
  const target = ordered.findIndex((item) => calendarItemKey(item) === targetKey);
  if (target < 0) return sortItemsForDate(items, date);
  ordered.splice(target + (placement === 'after' ? 1 : 0), 0, dragged);
  return ordered.map((item, displayOrder) => ({
    ...item, displayOrderByDate: { ...item.displayOrderByDate, [date]: displayOrder },
  }));
}

export function reorderForDateAt(
  items: CalendarItem[], date: string, draggedKey: string, renderedInsertionIndex: number,
) {
  const ordered = sortItemsForDate(items, date);
  const from = ordered.findIndex((item) => calendarItemKey(item) === draggedKey);
  if (from < 0) return ordered;
  const [dragged] = ordered.splice(from, 1);
  const insertionIndex = Math.max(0, Math.min(
    ordered.length,
    renderedInsertionIndex - (from < renderedInsertionIndex ? 1 : 0),
  ));
  ordered.splice(insertionIndex, 0, dragged);
  return ordered.map((item, displayOrder) => ({
    ...item, displayOrderByDate: { ...item.displayOrderByDate, [date]: displayOrder },
  }));
}

export function formatItemTimeRange(item: CalendarItem) {
  const originalStart = item.originalStartsAt ?? item.startsAt;
  if (item.allDay) return '하루 종일';
  const start = seoulClock(originalStart).slice(0, 5);
  if (!item.endsAt) return start;
  const end = seoulClock(item.endsAt).slice(0, 5);
  const startDate = seoulDateKey(originalStart);
  const endDate = seoulDateKey(item.endsAt);
  if (startDate === endDate) return `${start}–${end}`;
  return `${startDate.slice(5).replace('-', '/')} ${start}–${endDate.slice(5).replace('-', '/')} ${end}`;
}

function seoulClock(value: string) {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  }).formatToParts(new Date(value));
  const part = (type: string) => parts.find((entry) => entry.type === type)?.value ?? '00';
  return `${part('hour')}:${part('minute')}:${part('second')}`;
}

function dateDistance(from: string, to: string) {
  const [fromYear, fromMonth, fromDay] = from.split('-').map(Number);
  const [toYear, toMonth, toDay] = to.split('-').map(Number);
  return Math.round((Date.UTC(toYear, toMonth - 1, toDay) - Date.UTC(fromYear, fromMonth - 1, fromDay)) / 86_400_000);
}
