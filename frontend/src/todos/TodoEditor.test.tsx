import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { TodoEditor } from './TodoEditor';

afterEach(() => sessionStorage.clear());

it('preserves an existing timed todo time and submits a Seoul time as an ISO instant', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  const item: CalendarItem = {
    type: 'PERSONAL_TODO', id: 'todo-1', title: '발표 준비', note: null,
    startsAt: '2026-07-14T00:30:00Z', endsAt: null, allDay: false,
    completed: false, completedAt: null, color: '#7B2336', courseId: null, courseName: null,
    important: false, folderId: null, folderName: null, displayOrder: 0,
    displayOrderByDate: { '2026-07-14': 0 },
  };
  render(<TodoEditor item={item} selectedDate="2026-07-14" onSave={onSave} onDelete={vi.fn()} onClose={vi.fn()} />);

  expect(screen.getByLabelText('시작 시간')).toHaveValue('09:30');
  fireEvent.change(screen.getByLabelText('시작 시간'), { target: { value: '10:15' } });
  fireEvent.click(screen.getByRole('button', { name: '변경 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    allDay: false,
    dueAt: '2026-07-14T01:15:00.000Z',
  })));
});

it('submits a date only for an all-day todo', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" onSave={onSave} onClose={vi.fn()} />);

  expect(screen.queryByLabelText('할 일 시간')).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '책 반납' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    allDay: true,
    dueAt: '2026-07-14',
  })));
});

it('submits an inclusive all-day range with a palette color, importance, and folder', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" folders={[{ id: 'folder-study', name: '학업', collapsed: false }]}
    onSave={onSave} onClose={vi.fn()} />);

  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '시험 준비' } });
  fireEvent.change(screen.getByLabelText('종료 날짜'), { target: { value: '2026-07-16' } });
  fireEvent.click(screen.getByRole('radio', { name: '보라색' }));
  const important = screen.getByLabelText('중요한 할 일');
  expect(important.closest('label')).toHaveClass('check-label');
  fireEvent.click(important);
  fireEvent.change(screen.getByLabelText('할 일 폴더'), { target: { value: 'folder-study' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    dueAt: '2026-07-14',
    endsAt: '2026-07-17',
    allDay: true,
    color: '#7C3AED',
    important: true,
    folderId: 'folder-study',
  })));
});

it('submits timed start and end instants in Korea time', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" folders={[]} onSave={onSave} onClose={vi.fn()} />);

  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '발표 연습' } });
  fireEvent.click(screen.getByLabelText('하루 종일'));
  fireEvent.change(screen.getByLabelText('시작 시간'), { target: { value: '10:30' } });
  fireEvent.change(screen.getByLabelText('종료 시간'), { target: { value: '12:00' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    dueAt: '2026-07-14T01:30:00.000Z',
    endsAt: '2026-07-14T03:00:00.000Z',
    allDay: false,
  })));
});
