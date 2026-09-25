import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { WeekBoard } from './WeekBoard';
import { CalendarBoard } from './CalendarBoard';
import type { CalendarItem } from '../api/calendar';
const common = { items: [], selectedDate: '2026-09-01', onPrevious: vi.fn(), onNext: vi.fn(), onToday: vi.fn(), onExpandWeek: vi.fn(), onSelectDate: vi.fn(), onSelectItem: vi.fn() };
it('omits a wholly unused final week without losing dates in six-week months', () => {
  const { rerender } = render(<CalendarBoard {...common} month={new Date(2026, 8, 1)} />);
  expect(screen.getAllByLabelText(/Todo 놓기/)).toHaveLength(35);
  expect(screen.getByRole('button', { name: '2026년 9월 30일 선택' })).toBeInTheDocument();
  rerender(<CalendarBoard {...common} month={new Date(2026, 7, 1)} />);
  expect(screen.getAllByLabelText(/Todo 놓기/)).toHaveLength(42);
  expect(screen.getByRole('button', { name: '2026년 8월 31일 선택' })).toBeInTheDocument();
});
it('opens the selected day from the hidden item count', () => {
  const items: CalendarItem[] = Array.from({ length: 5 }, (_, i) => ({ type: 'PERSONAL_TODO', id: String(i), title: `할 일 ${i}`, startsAt: '2026-09-01T00:00:00+09:00', endsAt: null, allDay: true, completed: false, completedAt: null, color: '#7b2336', courseId: null, courseName: null, important: false, folderId: null, folderName: null, displayOrder: i, displayOrderByDate: {} }));
  const onSelectDate = vi.fn();
  render(<CalendarBoard {...common} items={items} onSelectDate={onSelectDate} month={new Date(2026, 8, 1)} />);
  fireEvent.click(screen.getByRole('button', { name: /2026-09-01.*2개/ }));
  expect(onSelectDate).toHaveBeenCalledWith('2026-09-01');
});

it('selects a date from the compact week strip and keeps its add action available', () => {
  const onSelectDate = vi.fn();
  const onCreate = vi.fn();
  const scroll = vi.fn();
  const { container } = render(<WeekBoard {...common} weekStart="2026-08-30" onThisWeek={vi.fn()}
    onToggle={vi.fn()} onCreate={onCreate} onSelectDate={onSelectDate} />);
  const day = container.querySelector('#agenda-2026-09-01')!;
  Object.defineProperty(day, 'scrollIntoView', { value: scroll });
  fireEvent.click(screen.getByRole('button', { name: '2026-09-01 할 일로 이동' }));
  expect(onSelectDate).toHaveBeenCalledWith('2026-09-01');
  expect(scroll).toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: '2026년 9월 1일 새 할 일' }));
  expect(onCreate).toHaveBeenCalledWith('2026-09-01');
  expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
});
