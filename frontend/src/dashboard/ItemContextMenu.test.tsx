import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { ItemContextMenu } from './ItemContextMenu';

const item: CalendarItem = {
  type: 'PERSONAL_TODO', id: 'todo-1', title: '시험 준비', startsAt: '2026-07-23T00:00:00Z',
  endsAt: null, allDay: false, completed: false, completedAt: null, note: null, color: '#2563EB',
  courseId: null, courseName: null, important: false, folderId: null, folderName: null,
  displayOrder: 0, displayOrderByDate: {},
};

it('requests deletion and closes with Escape', () => {
  const onRequestDelete = vi.fn();
  const onClose = vi.fn();
  render(<ItemContextMenu item={item} x={30} y={40} onRequestDelete={onRequestDelete} onClose={onClose} />);

  fireEvent.click(screen.getByRole('menuitem', { name: '삭제' }));
  expect(onRequestDelete).toHaveBeenCalledWith(item);
  fireEvent.keyDown(document, { key: 'Escape' });
  expect(onClose).toHaveBeenCalled();
});
