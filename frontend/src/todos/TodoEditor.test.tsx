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
  };
  render(<TodoEditor item={item} selectedDate="2026-07-14" onSave={onSave} onDelete={vi.fn()} onClose={vi.fn()} />);

  expect(screen.getByLabelText('할 일 시간')).toHaveValue('09:30');
  fireEvent.change(screen.getByLabelText('할 일 시간'), { target: { value: '10:15' } });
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
