import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { TodoLibrary } from './TodoLibrary';

function todo(id: string, title: string, displayOrder: number): CalendarItem {
  return {
    type: 'PERSONAL_TODO', id, title, startsAt: '2026-09-21T00:00:00Z', originalStartsAt: '2026-09-21T00:00:00Z',
    endsAt: null, allDay: true, completed: false, completedAt: null, color: '#7B2336', courseId: null,
    courseName: null, important: false, displayOrder,
    displayOrderByDate: {}, scheduledDate: null, inLibrary: true, userModified: true,
    plannedStartAt: null, plannedEndAt: null,
  };
}

it('shows one flat unscheduled list', () => {
  render(<TodoLibrary items={[todo('1', '첫 번째', 0)]} onCreateTodo={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} />);

  expect(screen.getByRole('heading', { name: '미배치 Todo' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '첫 번째 할 일 열기' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '미배치 Todo 추가하기' })).toBeInTheDocument();
});

it('reorders Todo cards in the flat list', () => {
  const onReorderItems = vi.fn();
  render(<TodoLibrary items={[todo('1', '첫 번째', 0), todo('2', '두 번째', 1)]}
    onCreateTodo={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()} onReorderItems={onReorderItems} />);
  const transfer = { setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:1'),
    setDragImage: vi.fn(), effectAllowed: '', dropEffect: '' };
  const first = screen.getByRole('button', { name: '첫 번째 할 일 열기' }).closest('li')!;
  const second = screen.getByRole('button', { name: '두 번째 할 일 열기' }).closest('li')!;
  vi.spyOn(second, 'getBoundingClientRect').mockReturnValue({ top: 0, bottom: 48, left: 0, right: 300,
    width: 300, height: 48, x: 0, y: 0, toJSON: () => ({}) });
  fireEvent.dragStart(first, { dataTransfer: transfer });
  fireEvent.dragEnter(second, { dataTransfer: transfer, clientY: 40 });
  fireEvent.drop(second, { dataTransfer: transfer, clientY: 40 });
  expect(onReorderItems).toHaveBeenCalledWith(['PERSONAL_TODO:2', 'PERSONAL_TODO:1']);
});
