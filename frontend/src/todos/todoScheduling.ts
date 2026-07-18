import type { CalendarItem } from '../api/calendar';
import { addDaysToDateKey, seoulDateKey } from '../dashboard/CalendarBoard';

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

export function reorderForDate(items: CalendarItem[], draggedId: string, targetId: string) {
  const ordered = [...items].sort((left, right) => left.displayOrder - right.displayOrder
    || left.startsAt.localeCompare(right.startsAt) || left.title.localeCompare(right.title, 'ko'));
  const from = ordered.findIndex((item) => item.id === draggedId);
  const to = ordered.findIndex((item) => item.id === targetId);
  if (from < 0 || to < 0 || from === to) return ordered;
  const [dragged] = ordered.splice(from, 1);
  ordered.splice(to, 0, dragged);
  return ordered.map((item, displayOrder) => ({ ...item, displayOrder }));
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
