import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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
  fireEvent.change(screen.getByLabelText('부가 설명 또는 과목명'), { target: { value: '자료구조' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    allDay: true,
    dueAt: '2026-07-14',
    subject: '자료구조',
  })));
});

it('offers existing course names and submits a blank subject as unclassified', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14"
    courses={[{ id: 'course-1', name: '운영체제', color: '#2563EB' }]}
    onSave={onSave} onClose={vi.fn()} />);

  const subject = screen.getByLabelText('부가 설명 또는 과목명');
  expect(subject).toHaveAttribute('placeholder', '미분류•기타');
  expect(document.querySelector('option[value="운영체제"]')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '개인 할 일' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ subject: null })));
});

it('keeps the compact delete action beside close in the editor header', () => {
  const item: CalendarItem = {
    type: 'PERSONAL_TODO', id: 'todo-delete', title: '삭제할 일', note: null,
    startsAt: '2026-07-14T00:00:00Z', endsAt: null, allDay: true,
    completed: false, completedAt: null, color: '#7B2336', courseId: null, courseName: '미분류•기타',
    important: false, folderId: null, folderName: null, displayOrder: 0, displayOrderByDate: {},
  };
  render(<TodoEditor item={item} selectedDate="2026-07-14"
    onSave={vi.fn()} onDelete={vi.fn()} onClose={vi.fn()} />);

  const actions = screen.getByRole('button', { name: '삭제' }).parentElement;
  expect(actions).toHaveClass('todo-editor-header-actions');
  expect(within(actions!).getByRole('button', { name: '닫기' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '할 일 삭제' })).not.toBeInTheDocument();
});

it('submits an inclusive all-day range without mixing in library folder assignment', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" onSave={onSave} onClose={vi.fn()} />);

  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '시험 준비' } });
  fireEvent.change(screen.getByLabelText('종료 날짜'), { target: { value: '2026-07-16' } });
  fireEvent.click(screen.getByRole('radio', { name: '보라색' }));
  const important = screen.getByLabelText('중요한 할 일');
  expect(important.closest('label')).toHaveClass('check-label');
  fireEvent.click(important);
  expect(screen.queryByLabelText('할 일 폴더')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    dueAt: '2026-07-14',
    endsAt: '2026-07-17',
    allDay: true,
    color: '#7C3AED',
    important: true,
    folderId: null,
  })));
});

it('submits timed start and end instants in Korea time', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" onSave={onSave} onClose={vi.fn()} />);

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
