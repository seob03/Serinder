import type { CalendarItem } from '../api/calendar';

export function visibleCourseName(item: Pick<CalendarItem, 'courseName'>) {
  const label = item.courseName?.trim();
  return label || null;
}
