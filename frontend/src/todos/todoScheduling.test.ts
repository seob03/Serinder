import { expect, it } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { moveTodoToDate, reorderForDate, reorderForDateAt } from './todoScheduling';

function todo(overrides: Partial<CalendarItem> = {}): CalendarItem {
  return {
    type: 'PERSONAL_TODO', id: 'todo-1', title: '발표 준비', startsAt: '2026-07-14T01:30:00Z',
    endsAt: '2026-07-14T03:00:00Z', allDay: false, completed: false, completedAt: null,
    note: null, color: '#2563EB', courseId: null, courseName: null, important: false,
    folderId: null, folderName: null, displayOrder: 0, displayOrderByDate: {}, ...overrides,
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

it('assigns stable date-scoped display orders without changing another date', () => {
  const first = todo({ id: 'first', displayOrderByDate: { '2026-07-14': 0, '2026-07-15': 2 } });
  const imported = todo({ type: 'IMPORTED_EVENT', id: 'event', displayOrderByDate: { '2026-07-14': 1 } });
  const last = todo({ id: 'last', displayOrderByDate: { '2026-07-14': 2 } });
  const reordered = reorderForDate(
    [first, imported, last], '2026-07-14', 'PERSONAL_TODO:last', 'PERSONAL_TODO:first');
  expect(reordered.map((item) => [item.id, item.displayOrderByDate['2026-07-14']]))
    .toEqual([['last', 0], ['first', 1], ['event', 2]]);
  expect(reordered.find((item) => item.id === 'first')?.displayOrderByDate['2026-07-15']).toBe(2);
});

it('inserts a dragged item immediately before the target in either direction', () => {
  const first = todo({ id: 'first', displayOrderByDate: { '2026-07-14': 0 } });
  const middle = todo({ id: 'middle', displayOrderByDate: { '2026-07-14': 1 } });
  const last = todo({ id: 'last', displayOrderByDate: { '2026-07-14': 2 } });

  expect(reorderForDate([first, middle, last], '2026-07-14',
    'PERSONAL_TODO:first', 'PERSONAL_TODO:last', 'before').map((item) => item.id))
    .toEqual(['middle', 'first', 'last']);
  expect(reorderForDate([first, middle, last], '2026-07-14',
    'PERSONAL_TODO:last', 'PERSONAL_TODO:first', 'before').map((item) => item.id))
    .toEqual(['last', 'first', 'middle']);
});

it('inserts after the final item', () => {
  const first = todo({ id: 'first', displayOrderByDate: { '2026-07-14': 0 } });
  const middle = todo({ id: 'middle', displayOrderByDate: { '2026-07-14': 1 } });
  const last = todo({ id: 'last', displayOrderByDate: { '2026-07-14': 2 } });

  expect(reorderForDate([first, middle, last], '2026-07-14',
    'PERSONAL_TODO:first', 'PERSONAL_TODO:last', 'after').map((item) => item.id))
    .toEqual(['middle', 'last', 'first']);
});

it('uses the rendered insertion slot after removing the dragged item', () => {
  const first = todo({ id: 'first', displayOrderByDate: { '2026-07-14': 0 } });
  const middle = todo({ id: 'middle', displayOrderByDate: { '2026-07-14': 1 } });
  const last = todo({ id: 'last', displayOrderByDate: { '2026-07-14': 2 } });

  expect(reorderForDateAt([first, middle, last], '2026-07-14',
    'PERSONAL_TODO:first', 3).map((item) => item.id))
    .toEqual(['middle', 'last', 'first']);
  expect(reorderForDateAt([first, middle, last], '2026-07-14',
    'PERSONAL_TODO:last', 1).map((item) => item.id))
    .toEqual(['first', 'last', 'middle']);
});
