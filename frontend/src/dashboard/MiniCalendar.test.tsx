import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { MiniCalendar } from './MiniCalendar';
import { miniCalendarRange } from './calendarDates';

function todo(overrides: Partial<CalendarItem>): CalendarItem {
  return {
    type: 'PERSONAL_TODO', id: 'todo', title: '할 일',
    startsAt: '2026-09-22T00:00:00+09:00', endsAt: null, allDay: true,
    completed: false, completedAt: null, color: '#7B2336', courseId: null,
    courseName: null, important: false, displayOrder: 0, displayOrderByDate: {},
    ...overrides,
  };
}

it('shows counts without Todo titles and selects an adjacent-month date', () => {
  const onSelectDate = vi.fn();
  render(<MiniCalendar month={new Date(2026, 8, 1)} selectedDate="2026-09-22" visibleWeekStart="2026-09-20"
    items={[todo({ id: 'one', title: '긴 과제 제목' })]}
    onPrevious={vi.fn()} onNext={vi.fn()} onToday={vi.fn()} onSelectDate={onSelectDate} />);

  expect(screen.getByRole('grid', { name: '2026년 9월 미니 달력' })).toBeInTheDocument();
  expect(screen.queryByText('긴 과제 제목')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '2026년 9월 22일, 일정 1개' }))
    .toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByRole('button', { name: '2026년 9월 20일, 일정 없음' }).parentElement)
    .toHaveClass('is-visible-week', 'is-week-start');
  expect(screen.getByRole('button', { name: '2026년 9월 26일, 일정 없음' }).parentElement)
    .toHaveClass('is-visible-week', 'is-week-end');
  expect(screen.getByRole('button', { name: '2026년 9월 27일, 일정 없음' }).parentElement)
    .not.toHaveClass('is-visible-week');

  fireEvent.click(screen.getByRole('button', { name: '2026년 10월 1일, 일정 없음' }));
  expect(onSelectDate).toHaveBeenCalledWith('2026-10-01');
});

it('returns a grid-aligned exclusive fetch range', () => {
  expect(miniCalendarRange(new Date(2026, 8, 1))).toEqual({
    from: '2026-08-30',
    to: '2026-10-04',
  });
});
