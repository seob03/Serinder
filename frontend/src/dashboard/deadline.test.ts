import { expect, it } from 'vitest';
import { deadlineLabel } from './deadline';

it('formats deadlines by Korean calendar-day distance', () => {
  expect(deadlineLabel('2026-07-26T14:59:59Z', '2026-07-23')).toBe('마감까지 3일');
  expect(deadlineLabel('2026-07-23T14:59:59Z', '2026-07-23')).toBe('오늘 마감');
  expect(deadlineLabel('2026-07-21T14:59:59Z', '2026-07-23')).toBe('2일 지남');
  expect(deadlineLabel(null, '2026-07-23')).toBeNull();
});
