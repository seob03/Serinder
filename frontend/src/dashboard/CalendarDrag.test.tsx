import { createEvent, fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { CalendarBoard } from './CalendarBoard';
import { TodayPanel } from './TodayPanel';
import { WeekBoard } from './WeekBoard';

const item = (id: string, title: string): CalendarItem => ({
  type: 'PERSONAL_TODO', id, title, startsAt: '2026-07-14T00:00:00Z', endsAt: null,
  allDay: true, completed: false, completedAt: null, note: null, color: '#2563EB',
  courseId: null, courseName: null, important: false, folderId: null, folderName: null, displayOrder: 0,
  displayOrderByDate: { '2026-07-14': 0 },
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

  render(<WeekBoard {...common} weekStart="2026-07-12" onThisWeek={vi.fn()} onShowMonth={vi.fn()}
    onToggle={vi.fn()} onCreate={vi.fn()} />);
  const weekDay = screen.getByLabelText('2026-07-18 Todo 놓기');
  fireEvent.drop(weekDay, { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:todo-1', '2026-07-18');
});

it('starts ordering from the whole card while the grip remains a visual hint', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn(), effectAllowed: '', dropEffect: '',
  };
  render(<TodayPanel date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onReorder={onReorder} />);

  expect(screen.queryByRole('button', { name: /위로 이동|아래로 이동/ })).not.toBeInTheDocument();
  fireEvent.dragStart(screen.getByRole('listitem', { name: '첫 번째 일정' }), { dataTransfer });
  expect(dataTransfer.setData).toHaveBeenCalledWith('application/x-serinder-item', 'PERSONAL_TODO:first');
  expect(screen.queryByRole('button', { name: '첫 번째 일정 이동' })).not.toBeInTheDocument();
});

it('shows and drops into the exact insertion slot', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodayPanel date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onReorder={onReorder} />);

  const slot = screen.getByLabelText('두 번째 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-active', 'true');
  expect(screen.getByText('여기에 놓기')).toBeInTheDocument();
  fireEvent.drop(slot, { dataTransfer });
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 'PERSONAL_TODO:second', 'before');
});

it('drops on either half of a target card in one attempt', () => {
  const onReorder = vi.fn();
  const onDropItem = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodayPanel date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()}
    onDropItem={onDropItem} onReorder={onReorder} />);

  const card = screen.getByRole('listitem', { name: '첫 번째 일정' });
  const target = screen.getByLabelText('두 번째 완료').closest('li');
  expect(target).not.toBeNull();
  vi.spyOn(target!, 'getBoundingClientRect').mockReturnValue({
    top: 100, bottom: 180, left: 0, right: 300, width: 300, height: 80, x: 0, y: 100, toJSON: () => ({}),
  });

  fireEvent.dragStart(card, { dataTransfer });
  const upperHalf = createEvent.dragOver(target!, { dataTransfer });
  Object.defineProperty(upperHalf, 'clientY', { value: 120 });
  fireEvent(target!, upperHalf);
  fireEvent.drop(target!, { dataTransfer });
  expect(onReorder).toHaveBeenLastCalledWith('PERSONAL_TODO:first', 'PERSONAL_TODO:second', 'before');

  fireEvent.dragStart(card, { dataTransfer });
  const lowerHalf = createEvent.dragOver(target!, { dataTransfer });
  Object.defineProperty(lowerHalf, 'clientY', { value: 160 });
  fireEvent(target!, lowerHalf);
  fireEvent.drop(target!, { dataTransfer });
  expect(onReorder).toHaveBeenLastCalledWith('PERSONAL_TODO:first', 'PERSONAL_TODO:second', 'after');
  expect(onDropItem).not.toHaveBeenCalled();
});

it('still schedules a sidebar todo when it is dropped over a day card', () => {
  const onDropItem = vi.fn();
  const dataTransfer = {
    getData: vi.fn().mockReturnValue('PERSONAL_TODO:sidebar'), dropEffect: '',
  };
  render(<TodayPanel date="2026-07-14" items={[item('scheduled', '예정된 일정')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onDropItem={onDropItem} />);

  const target = screen.getByLabelText('예정된 일정 완료').closest('li');
  expect(target).not.toBeNull();
  fireEvent.drop(target!, { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:sidebar');
});

it('accepts a todo drop on an empty selected date', () => {
  const onDropItem = vi.fn();
  const dataTransfer = { getData: vi.fn().mockReturnValue('PERSONAL_TODO:todo-1'), dropEffect: '' };
  render(<TodayPanel date="2026-07-18" items={[]} error="" onToggle={vi.fn()} onSelect={vi.fn()}
    onCreate={vi.fn()} onDropItem={onDropItem} />);
  fireEvent.drop(screen.getByLabelText('2026-07-18 Todo 놓기'), { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:todo-1');
});

it('shows timed ranges without arrow reorder controls', () => {
  const timed = { ...item('first', '시간 일정'), allDay: false,
    startsAt: '2026-07-14T00:00:00Z', endsAt: '2026-07-14T02:00:00Z' };
  render(<TodayPanel date="2026-07-14" items={[timed, item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onReorder={vi.fn()} />);
  expect(screen.getByText('09:00–11:00')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /위로 이동|아래로 이동/ })).not.toBeInTheDocument();
});
