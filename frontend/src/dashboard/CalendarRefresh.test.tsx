import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { WeekBoard } from './WeekBoard';
const common = { items: [], selectedDate: '2026-09-01', onPrevious: vi.fn(), onNext: vi.fn(), onSelectDate: vi.fn(), onSelectItem: vi.fn() };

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
