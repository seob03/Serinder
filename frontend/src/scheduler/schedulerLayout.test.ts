import { describe, expect, it } from 'vitest';
import {
  buildPlan,
  ddayLabel,
  layoutOverlaps,
  minutesFromPlannedInstant,
  plannedMinutesRange,
  planStartFromPointer,
  snapMinutes,
} from './schedulerLayout';

describe('weekly scheduler layout', () => {
  it('snaps to 30-minute rows and keeps plans inside 08:00–24:00', () => {
    expect(snapMinutes(8 * 60 + 14)).toBe(8 * 60);
    expect(snapMinutes(8 * 60 + 16)).toBe(8 * 60 + 30);
    expect(snapMinutes(24 * 60)).toBe(23 * 60 + 30);
  });

  it('places a dragged block by its original grab point and preserves its duration at boundaries', () => {
    expect(planStartFromPointer(14 * 60, 90, 120)).toBe(12 * 60 + 30);
    expect(planStartFromPointer(8 * 60, 90, 120)).toBe(8 * 60);
    expect(planStartFromPointer(24 * 60, 30, 120)).toBe(22 * 60);
  });

  it('creates a one-hour Seoul plan and preserves duration when moved', () => {
    const plan = buildPlan('2026-08-12', 10 * 60 + 30);
    expect(plan).toEqual({
      plannedStartAt: '2026-08-12T01:30:00.000Z',
      plannedEndAt: '2026-08-12T02:30:00.000Z',
    });
    expect(minutesFromPlannedInstant(plan.plannedStartAt)).toBe(10 * 60 + 30);

    const moved = buildPlan('2026-08-13', 14 * 60, 90);
    expect(moved.plannedEndAt).toBe('2026-08-13T06:30:00.000Z');
  });

  it('keeps a block ending at midnight inside the current day grid', () => {
    expect(plannedMinutesRange(
      '2026-08-12T14:00:00.000Z',
      '2026-08-12T15:00:00.000Z',
    )).toEqual({ start: 23 * 60, end: 24 * 60, duration: 60 });
  });

  it('formats deadline distance without changing the deadline meaning', () => {
    expect(ddayLabel('2026-08-14', '2026-08-11')).toBe('D-3');
    expect(ddayLabel('2026-08-11', '2026-08-11')).toBe('D-DAY');
    expect(ddayLabel('2026-08-09', '2026-08-11')).toBe('D+2');
  });

  it('places overlapping blocks in side-by-side lanes for each collision group', () => {
    const result = layoutOverlaps([
      { id: 'a', start: 540, end: 660 },
      { id: 'b', start: 600, end: 720 },
      { id: 'c', start: 750, end: 810 },
    ]);
    expect(result.get('a')).toEqual({ lane: 0, laneCount: 2 });
    expect(result.get('b')).toEqual({ lane: 1, laneCount: 2 });
    expect(result.get('c')).toEqual({ lane: 0, laneCount: 1 });
  });
});
