import { expect, it } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { moveTodoToDate, reorderForDate } from './todoScheduling';

function todo(overrides: Partial<CalendarItem> = {}): CalendarItem {
  return {
    type: 'PERSONAL_TODO', id: 'todo-1', title: '발표 준비', startsAt: '2026-07-14T01:30:00Z',
    endsAt: '2026-07-14T03:00:00Z', allDay: false, completed: false, completedAt: null,
    note: null, color: '#2563EB', courseId: null, courseName: null, important: false,
    folderId: null, folderName: null, displayOrder: 0, ...overrides,
  };
}

it('moves a timed todo to a Korea date while preserving its local time and duration', () => {
  expect(moveTodoToDate(todo(), '2026-07-18')).toEqual({
    dueAt: '2026-07-18T01:30:00.000Z',
    endsAt: '2026-07-18T03:00:00.000Z',
  });
});

it('moves an all-day range while preserving its number of days', () => {
  const item = todo({ startsAt: '2026-07-13T15:00:00Z', endsAt: '2026-07-16T15:00:00Z', allDay: true });
  expect(moveTodoToDate(item, '2026-07-20')).toEqual({ dueAt: '2026-07-20', endsAt: '2026-07-23' });
});

it('assigns stable display orders after native list reordering', () => {
  const first = todo({ id: 'first', displayOrder: 0 });
  const imported = todo({ type: 'IMPORTED_EVENT', id: 'event', displayOrder: 1 });
  const last = todo({ id: 'last', displayOrder: 2 });
  expect(reorderForDate([first, imported, last], 'last', 'first').map((item) => [item.id, item.displayOrder]))
    .toEqual([['last', 0], ['first', 1], ['event', 2]]);
});
