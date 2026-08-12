import { expect, it } from 'vitest';
import { deadlineLabel } from './deadline';

it('formats deadlines by Korean calendar-day distance', () => {
  expect(deadlineLabel('2026-07-26T14:59:59Z', '2026-07-23')).toBe('D-3');
  expect(deadlineLabel('2026-07-23T14:59:59Z', '2026-07-23')).toBe('D-DAY');
  expect(deadlineLabel('2026-07-21T14:59:59Z', '2026-07-23')).toBe('D+2');
  expect(deadlineLabel(null, '2026-07-23')).toBeNull();
});

it('treats an all-day end as an exclusive boundary', () => {
  expect(deadlineLabel('2026-07-24T15:00:00Z', '2026-07-24', true)).toBe('D-DAY');
  expect(deadlineLabel('2026-07-27T15:00:00Z', '2026-07-24', true)).toBe('D-3');
});
