import { createEvent, fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { DayTodoList } from './DayTodoList';

const item = (id: string, title: string): CalendarItem => ({
  type: 'PERSONAL_TODO', id, title, startsAt: '2026-07-14T00:00:00Z', endsAt: null,
  allDay: true, completed: false, completedAt: null, note: null, color: '#2563EB',
  courseId: null, courseName: null, important: false, folderId: null, folderName: null, displayOrder: 0,
  displayOrderByDate: { '2026-07-14': 0 },
});

it('checks and opens a dated todo card', () => {
  const onToggle = vi.fn();
  const onSelect = vi.fn();
  const todo = item('todo-1', '자료구조 복습');
  render(<DayTodoList date="2026-07-14" items={[todo]} onToggle={onToggle} onSelect={onSelect} />);

  fireEvent.click(screen.getByRole('checkbox', { name: '자료구조 복습 완료' }));
  expect(onToggle).toHaveBeenCalledWith(todo);
  fireEvent.click(screen.getByRole('button', { name: '자료구조 복습 일정 열기' }));
  expect(onSelect).toHaveBeenCalledWith(todo);
});

it('drops an unscheduled todo on an empty date', () => {
  const onDropItem = vi.fn();
  const dataTransfer = { getData: vi.fn().mockReturnValue('PERSONAL_TODO:todo-1'), dropEffect: '' };
  render(<DayTodoList date="2026-07-18" items={[]} onToggle={vi.fn()} onSelect={vi.fn()} onDropItem={onDropItem} />);

  fireEvent.drop(screen.getByLabelText('2026-07-18 Todo 놓기'), { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:todo-1');
});

it('shows and drops into the exact insertion slot', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    onToggle={vi.fn()} onSelect={vi.fn()} onReorder={onReorder} />);

  fireEvent.dragStart(screen.getByRole('listitem', { name: '첫 번째 일정' }), { dataTransfer });
  const slot = screen.getByLabelText('두 번째 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-active', 'true');
  fireEvent.drop(slot, { dataTransfer });
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 'PERSONAL_TODO:second', 'before');
});

it('uses either half of a target card as a precise drop target', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    onToggle={vi.fn()} onSelect={vi.fn()} onReorder={onReorder} />);
  const target = screen.getByLabelText('두 번째 완료').closest('li')!;
  vi.spyOn(target, 'getBoundingClientRect').mockReturnValue({
    top: 100, bottom: 180, left: 0, right: 300, width: 300, height: 80, x: 0, y: 100, toJSON: () => ({}),
  });

  fireEvent.dragStart(screen.getByRole('listitem', { name: '첫 번째 일정' }), { dataTransfer });
  const lowerHalf = createEvent.dragOver(target, { dataTransfer });
  Object.defineProperty(lowerHalf, 'clientY', { value: 160 });
  fireEvent(target, lowerHalf);
  fireEvent.drop(target, { dataTransfer });
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 'PERSONAL_TODO:second', 'after');
});

it('clears an active insertion marker when the shared drag ends elsewhere', () => {
  const todos = [item('first', '첫 번째'), item('second', '두 번째')];
  const { rerender } = render(<DayTodoList date="2026-07-14" items={todos}
    onToggle={vi.fn()} onSelect={vi.fn()} draggedItemKey="PERSONAL_TODO:first" />);
  const slot = screen.getByLabelText('두 번째 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer: { getData: vi.fn(), dropEffect: '' } });
  expect(screen.getByText('여기에 놓기')).toBeInTheDocument();

  rerender(<DayTodoList date="2026-07-14" items={todos}
    onToggle={vi.fn()} onSelect={vi.fn()} draggedItemKey={null} />);
  expect(screen.queryByText('여기에 놓기')).not.toBeInTheDocument();
  expect(slot).toHaveAttribute('data-active', 'false');
});

it('keeps only the deadline status below the title on compact cards', () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2030-07-14T03:00:00Z'));
  const due = {
    ...item('due', '마감 일정'),
    endsAt: '2030-07-18T15:00:00Z',
    courseId: 'course-1',
    courseName: '자료구조',
  };
  render(<DayTodoList date="2026-07-14" items={[due]} onToggle={vi.fn()} onSelect={vi.fn()} />);

  expect(screen.getByText('자료구조')).toHaveClass('course-name');
  expect(screen.getByText('마감까지 4일')).toBeInTheDocument();
  expect(screen.queryByText(/오늘 기준/)).not.toBeInTheDocument();
  expect(screen.queryByText('미분류')).not.toBeInTheDocument();
  expect(screen.queryByText('할 일')).not.toBeInTheDocument();
  vi.useRealTimers();
});
