import type { CalendarItem } from '../api/calendar';

const SEOUL_DATE_FORMATTER = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit',
});

export function localDateKey(date: Date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

export function seoulDateKey(value: string) {
  const parts = SEOUL_DATE_FORMATTER.formatToParts(new Date(value));
  const part = (type: string) => parts.find((entry) => entry.type === type)?.value;
  return `${part('year')}-${part('month')}-${part('day')}`;
}

export function addDaysToDateKey(date: string, days: number) {
  const [year, month, day] = date.split('-').map(Number);
  const shifted = new Date(Date.UTC(year, month - 1, day + days));
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, '0')}-${String(shifted.getUTCDate()).padStart(2, '0')}`;
}

export function startOfWeekKey(date: string) {
  const [year, month, day] = date.split('-').map(Number);
  return addDaysToDateKey(date, -new Date(Date.UTC(year, month - 1, day)).getUTCDay());
}

export function seoulMidnight(date: string) {
  return new Date(`${date}T00:00:00+09:00`);
}

export function itemsForDate(items: CalendarItem[], date: string) {
  return items.filter((item) => itemOccursOnDate(item, date));
}

export function itemOccursOnDate(item: CalendarItem, date: string) {
  return seoulDateKey(item.startsAt) === date;
}

export function monthCells(month: Date) {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const start = new Date(month.getFullYear(), month.getMonth(), 1 - first.getDay());
  const lastDay = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const cellCount = Math.ceil((first.getDay() + lastDay) / 7) * 7;
  return Array.from({ length: cellCount }, (_, index) =>
    new Date(start.getFullYear(), start.getMonth(), start.getDate() + index));
}

export function miniCalendarRange(month: Date) {
  const cells = monthCells(month);
  return {
    from: localDateKey(cells[0]),
    to: addDaysToDateKey(localDateKey(cells[cells.length - 1]), 1),
  };
}
