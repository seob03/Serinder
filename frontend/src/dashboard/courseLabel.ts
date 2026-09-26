import type { CalendarItem } from '../api/calendar';

const HIDDEN_COURSE_LABELS = new Set([
  '미분류',
  '미분류/기타',
  '미분류•기타',
  '미분류·기타',
  '미분류.기타',
  '미분류 기타',
]);

export function visibleCourseName(item: Pick<CalendarItem, 'courseName'>) {
  const label = item.courseName?.trim();
  return label && !HIDDEN_COURSE_LABELS.has(label) ? label : null;
}
