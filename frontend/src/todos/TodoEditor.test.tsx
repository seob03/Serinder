import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { TodoEditor } from './TodoEditor';

afterEach(() => sessionStorage.clear());

it('edits an existing timed todo as a date-only deadline and hides time controls', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  const onClose = vi.fn();
  const item: CalendarItem = {
    type: 'PERSONAL_TODO', id: 'todo-1', title: '발표 준비',     startsAt: '2026-07-14T00:30:00Z', endsAt: null, allDay: false,
    completed: false, completedAt: null, color: '#7B2336', courseId: null, courseName: null,
    important: false, folderId: null, folderName: null, displayOrder: 0,
    displayOrderByDate: { '2026-07-14': 0 },
  };
  render(<TodoEditor item={item} selectedDate="2026-07-14" onSave={onSave} onDelete={vi.fn()} onClose={onClose} />);

  expect(screen.queryByLabelText('시작 시간')).not.toBeInTheDocument();
  expect(screen.queryByLabelText('하루 종일')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '닫기' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    allDay: true,
    dueAt: '2026-07-14',
  })));
  expect(onClose).toHaveBeenCalledOnce();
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

it('keeps importance in the editor header and puts delete beside save', () => {
  const item: CalendarItem = {
    type: 'PERSONAL_TODO', id: 'todo-delete', title: '삭제할 일',     startsAt: '2026-07-14T00:00:00Z', endsAt: null, allDay: true,
    completed: false, completedAt: null, color: '#7B2336', courseId: null, courseName: '미분류•기타',
    important: false, folderId: null, folderName: null, displayOrder: 0, displayOrderByDate: {},
  };
  const onDelete = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor item={item} selectedDate="2026-07-14"
    onSave={vi.fn()} onDelete={onDelete} onClose={vi.fn()} />);

  const important = screen.getByLabelText('중요한 할 일');
  expect(important.closest('.todo-editor-header-actions')).toHaveClass('todo-editor-header-actions');
  expect(important.closest('label')).toHaveClass('todo-editor-important-toggle');
  const actions = screen.getByRole('button', { name: '삭제' }).parentElement;
  expect(actions).toHaveClass('todo-editor-form-actions', 'is-editing');
  expect(within(actions!).getByRole('button', { name: '저장' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '닫기' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '할 일 삭제' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '삭제' }));
  const dialog = screen.getByRole('dialog', { name: '할 일 삭제 확인' });
  expect(within(dialog).getByText('삭제하면 복구할 수 없습니다.')).toBeInTheDocument();
  expect(onDelete).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole('button', { name: '삭제' }));
  expect(onDelete).toHaveBeenCalledOnce();
});

it('clears an unfinished new-todo draft whenever the editor closes', () => {
  const onClose = vi.fn();
  const { unmount } = render(<TodoEditor selectedDate="2026-07-14"
    onSave={vi.fn()} onClose={onClose} />);
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '남지 않아야 할 제목' } });
  fireEvent.click(screen.getByRole('button', { name: '취소' }));
  expect(onClose).toHaveBeenCalledOnce();
  unmount();

  render(<TodoEditor selectedDate="2026-07-15" onSave={vi.fn()} onClose={vi.fn()} />);
  expect(screen.getByLabelText('할 일 제목')).toHaveValue('');
});

it('styles the optional suffix separately and uses an accessible important toggle card', () => {
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()} />);

  expect(screen.getByText('(선택)')).toHaveClass('optional-label');
  expect(screen.getByText('(선택)').parentElement).toHaveClass('field-label-line');
  const important = screen.getByLabelText('중요한 할 일');
  expect(important.closest('label')).toHaveClass('important-toggle');
  expect(important.closest('label')).toHaveTextContent('중요 일정');
  expect(screen.queryByText('카드 모서리에 별로 표시해요.')).not.toBeInTheDocument();
  expect(screen.getByText('중요 일정')).toHaveClass('important-toggle-label');
  expect(important.closest('label')?.querySelector('.important-toggle-switch')).toBeInTheDocument();
  expect(important.closest('label')?.querySelector('svg')).not.toBeInTheDocument();
});

it('adds, edits, and deletes named colors inline', async () => {
  const palette = [
    { id: 'default-1', label: '기본 색상 1', color: '#7B2336', displayOrder: 0 },
    { id: 'default-2', label: '기본 색상 2', color: '#2563EB', displayOrder: 1 },
  ];
  const onAddColor = vi.fn().mockResolvedValue(undefined);
  const onUpdateColor = vi.fn().mockResolvedValue(undefined);
  const onDeleteColor = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()}
    palette={palette} onAddColor={onAddColor} onDeleteColor={onDeleteColor}
    onUpdateColor={onUpdateColor} />);

  fireEvent.click(screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' }));
  expect(screen.getAllByRole('option', { name: /색상 선택/ })).toHaveLength(2);
  expect(screen.queryByRole('radio', { name: /색상/ })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '색상 추가하기' }));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('색상 이름'), { target: { value: '운영체제' } });
  fireEvent.change(document.querySelector('input[type="color"]')!, { target: { value: '#ABCDEF' } });
  fireEvent.click(screen.getByRole('button', { name: '추가 완료' }));
  await waitFor(() => expect(onAddColor).toHaveBeenCalledWith('운영체제', '#ABCDEF'));

  fireEvent.click(screen.getByRole('button', { name: '기본 색상 1 옵션' }));
  fireEvent.click(screen.getByRole('button', { name: '수정' }));
  fireEvent.change(screen.getByLabelText('색상 이름'), { target: { value: '시험 준비' } });
  fireEvent.click(screen.getByRole('button', { name: '수정 완료' }));
  await waitFor(() => expect(onUpdateColor).toHaveBeenCalledWith('default-1', '시험 준비', '#7B2336'));

  fireEvent.click(screen.getByRole('button', { name: '기본 색상 2 옵션' }));
  fireEvent.click(screen.getByRole('button', { name: '삭제' }));
  expect(onDeleteColor).toHaveBeenCalledWith('default-2');
});

it('shows a brief notice instead of deleting the final color', () => {
  const onDeleteColor = vi.fn();
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()}
    palette={[{ id: 'only', label: '기본 색상 1', color: '#7B2336', displayOrder: 0 }]}
    onDeleteColor={onDeleteColor} />);
  fireEvent.click(screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' }));
  fireEvent.click(screen.getByRole('button', { name: '기본 색상 1 옵션' }));
  fireEvent.click(screen.getByRole('button', { name: '삭제' }));
  expect(screen.getByRole('status')).toHaveTextContent('색상은 최소 1개가 있어야 해요.');
  expect(onDeleteColor).not.toHaveBeenCalled();
});

it('keeps start and end dates in one grid without exposing time assignment controls', () => {
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()} />);

  const dates = screen.getByLabelText('할 일 날짜').closest('.todo-date-grid');
  expect(dates).toContainElement(screen.getByLabelText('종료 날짜'));
  expect(screen.queryByLabelText('하루 종일')).not.toBeInTheDocument();
  expect(screen.queryByLabelText('시작 시간')).not.toBeInTheDocument();
});

it('submits an inclusive all-day range without mixing in library folder assignment', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" onSave={onSave} onClose={vi.fn()} />);

  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '시험 준비' } });
  fireEvent.change(screen.getByLabelText('종료 날짜'), { target: { value: '2026-07-16' } });
  fireEvent.click(screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' }));
  fireEvent.click(screen.getByRole('option', { name: '기본 색상 2 색상 선택' }));
  const important = screen.getByLabelText('중요한 할 일');
  expect(important.closest('label')).toHaveClass('important-toggle');
  fireEvent.click(important);
  expect(screen.queryByLabelText('할 일 폴더')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    dueAt: '2026-07-14',
    endsAt: '2026-07-17',
    allDay: true,
    color: '#2563EB',
    important: true,
    folderId: null,
  })));
});

it('uses the original deadline date when editing an item planned onto another day', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  const item: CalendarItem = {
    type: 'PERSONAL_TODO', id: 'planned', title: '발표 연습',
    startsAt: '2026-07-20T15:00:00Z', originalStartsAt: '2026-07-13T15:00:00Z',
    endsAt: '2026-07-14T15:00:00Z', allDay: true, completed: false, completedAt: null,
    color: '#7B2336', courseId: null, courseName: null, important: false,
    folderId: null, folderName: null, displayOrder: 0, displayOrderByDate: {},
    scheduledDate: '2026-07-21', plannedStartAt: '2026-07-21T01:00:00Z',
    plannedEndAt: '2026-07-21T02:00:00Z',
  };
  render(<TodoEditor item={item} selectedDate="2026-07-21" onSave={onSave} onClose={vi.fn()} />);

  expect(screen.getByLabelText('할 일 날짜')).toHaveValue('2026-07-14');
  fireEvent.click(screen.getByRole('button', { name: '저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    dueAt: '2026-07-14', endsAt: '2026-07-15', allDay: true,
  })));
});

it('shows scheduler placement separately and submits a changed placement date', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  const item: CalendarItem = {
    type: 'PERSONAL_TODO', id: 'planned', title: '발표 연습',
    startsAt: '2026-07-20T15:00:00Z', originalStartsAt: '2026-07-13T15:00:00Z',
    endsAt: '2026-07-14T15:00:00Z', allDay: true, completed: false, completedAt: null,
    color: '#7B2336', courseId: null, courseName: '운영체제', important: false,
    folderId: null, folderName: null, displayOrder: 0, displayOrderByDate: {},
    scheduledDate: '2026-07-21', plannedStartAt: '2026-07-21T01:00:00Z',
    plannedEndAt: '2026-07-21T02:30:00Z',
  };
  render(<TodoEditor item={item} selectedDate="2026-07-21" onSave={onSave} onClose={vi.fn()}
    placement={{ date: '2026-07-21', plannedStartAt: item.plannedStartAt, plannedEndAt: item.plannedEndAt }} />);

  expect(screen.getByText('현재 위치')).toBeInTheDocument();
  expect(screen.getByText('7월 21일 화요일')).toBeInTheDocument();
  expect(screen.queryByText('7월 21일 화요일 · 오전 10:00–11:30')).not.toBeInTheDocument();
  expect(screen.queryByText('⌖')).not.toBeInTheDocument();
  expect(screen.getByLabelText('이동할 날짜')).toHaveValue('2026-07-21');
  expect(screen.getByText('날짜를 바꾸면 기존 시간 배치는 해제되고, 선택한 날짜의 미배치 Todo로 이동해요.'))
    .toBeInTheDocument();
  expect(screen.queryByLabelText('할 일 날짜')).not.toBeInTheDocument();
  expect(screen.queryByLabelText('종료 날짜')).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '일정 범위' }));
  expect(screen.getByRole('button', { name: '일정 범위' }).querySelector('svg')).toBeInTheDocument();
  expect(screen.getByLabelText('할 일 날짜')).toHaveValue('2026-07-14');
  expect(screen.getByLabelText('종료 날짜')).toHaveValue('2026-07-14');
  fireEvent.change(screen.getByLabelText('이동할 날짜'), { target: { value: '2026-07-23' } });
  fireEvent.click(screen.getByRole('button', { name: '저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    title: '발표 연습', subject: '운영체제',
  }), '2026-07-23'));
});
