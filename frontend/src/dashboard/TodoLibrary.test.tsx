import { fireEvent, render, screen, within } from '@testing-library/react';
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

it('shows one flat archive list', () => {
  render(<TodoLibrary items={[todo('1', '첫 번째', 0)]} onCreateTodo={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} />);

  expect(screen.getByRole('heading', { name: '보관함' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '첫 번째 할 일 열기' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '보관함 Todo 추가하기' })).toBeInTheDocument();
});

it('shows named courses and hides unclassified labels', () => {
  const classified = { ...todo('1', '과제', 0), courseName: '자료구조', endsAt: '2030-07-18T15:00:00Z' };
  const unclassified = { ...todo('2', '개인 할 일', 1), courseName: '미분류•기타', endsAt: '2030-07-18T15:00:00Z' };
  render(<TodoLibrary items={[classified, unclassified]} onCreateTodo={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} />);

  expect(screen.getByText('자료구조')).toBeInTheDocument();
  expect(screen.queryByText('미분류•기타')).not.toBeInTheDocument();
});

it('places the course before the title in archive cards', () => {
  const item = { ...todo('1', '과제', 0), courseName: '자료구조' };
  render(<TodoLibrary items={[item]} onCreateTodo={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} />);

  const card = screen.getByRole('button', { name: '과제 할 일 열기' });
  const course = within(card).getByText('자료구조');
  const title = within(card).getByTitle('과제');
  expect(course.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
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
