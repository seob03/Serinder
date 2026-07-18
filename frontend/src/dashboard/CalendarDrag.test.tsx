import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { CalendarBoard } from './CalendarBoard';
import { TodayPanel } from './TodayPanel';
import { WeekBoard } from './WeekBoard';

const item = (id: string, title: string): CalendarItem => ({
  type: 'PERSONAL_TODO', id, title, startsAt: '2026-07-14T00:00:00Z', endsAt: null,
  allDay: true, completed: false, completedAt: null, note: null, color: '#2563EB',
  courseId: null, courseName: null, important: false, folderId: null, folderName: null, displayOrder: 0,
});

it('accepts a sidebar todo on month and week date surfaces', () => {
  const onDropItem = vi.fn();
  const dataTransfer = { getData: vi.fn().mockReturnValue('PERSONAL_TODO:todo-1'), dropEffect: '' };
  const common = { items: [], selectedDate: '2026-07-14', onPrevious: vi.fn(), onNext: vi.fn(), onSelectDate: vi.fn(), onSelectItem: vi.fn(), onDropItem };
  const { unmount } = render(<CalendarBoard {...common} month={new Date(2026, 6, 1)} onToday={vi.fn()} onExpandWeek={vi.fn()} />);
  const monthCell = screen.getByLabelText('2026-07-18 Todo 놓기');
  fireEvent.dragOver(monthCell, { dataTransfer });
  fireEvent.drop(monthCell, { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:todo-1', '2026-07-18');
  unmount();

  render(<WeekBoard {...common} weekStart="2026-07-12" onThisWeek={vi.fn()} onShowMonth={vi.fn()} />);
  const weekDay = screen.getByLabelText('2026-07-18 Todo 놓기');
  fireEvent.drop(weekDay, { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:todo-1', '2026-07-18');
});

it('reorders native draggable items in the selected-day list', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'), effectAllowed: '', dropEffect: '',
  };
  render(<TodayPanel date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onReorder={onReorder} />);
  fireEvent.dragStart(screen.getByLabelText('첫 번째 순서 이동'), { dataTransfer });
  fireEvent.drop(screen.getByLabelText('두 번째 순서 이동'), { dataTransfer });
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 'PERSONAL_TODO:second');
});
