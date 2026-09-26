import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { ItemContextMenu } from './ItemContextMenu';

const item: CalendarItem = {
  type: 'PERSONAL_TODO', id: 'todo-1', title: '시험 준비', startsAt: '2026-07-23T00:00:00Z',
  endsAt: null, allDay: false, completed: false, completedAt: null, color: '#2563EB',
  courseId: null, courseName: null, important: false,
  displayOrder: 0, displayOrderByDate: {},
};

it('offers archive and deletion for a personal todo and closes with Escape', () => {
  const onRequestDelete = vi.fn();
  const onArchive = vi.fn();
  const onClose = vi.fn();
  render(<ItemContextMenu item={item} x={30} y={40} onRequestDelete={onRequestDelete}
    onArchive={onArchive} onRestore={vi.fn()} onClose={onClose} />);

  fireEvent.click(screen.getByRole('menuitem', { name: '보관' }));
  expect(onArchive).toHaveBeenCalledWith(item);
  fireEvent.click(screen.getByRole('menuitem', { name: '삭제' }));
  expect(onRequestDelete).toHaveBeenCalledWith(item);
  fireEvent.keyDown(document, { key: 'Escape' });
  expect(onClose).toHaveBeenCalled();
});

it('lets an imported event be archived without offering deletion', () => {
  const imported = { ...item, type: 'IMPORTED_EVENT' as const, courseId: 'course-1', courseName: '자료구조' };
  const onArchive = vi.fn();
  const onRequestDelete = vi.fn();
  render(<ItemContextMenu item={imported} x={30} y={40} onRequestDelete={onRequestDelete}
    onArchive={onArchive} onRestore={vi.fn()} onClose={vi.fn()} />);

  fireEvent.click(screen.getByRole('menuitem', { name: '보관' }));
  expect(onArchive).toHaveBeenCalledWith(imported);
  expect(screen.queryByRole('menuitem', { name: '삭제' })).not.toBeInTheDocument();
  expect(onRequestDelete).not.toHaveBeenCalled();
});

it('offers restore instead of archive for a library item', () => {
  const archived = { ...item, inLibrary: true, scheduledDate: null };
  const onRestore = vi.fn();
  render(<ItemContextMenu item={archived} x={30} y={40} onRequestDelete={vi.fn()}
    onArchive={vi.fn()} onRestore={onRestore} onClose={vi.fn()} />);

  fireEvent.click(screen.getByRole('menuitem', { name: '보관 해제' }));
  expect(onRestore).toHaveBeenCalledWith(archived);
  expect(screen.queryByRole('menuitem', { name: '보관' })).not.toBeInTheDocument();
});
