import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem, TodoFolder } from '../api/calendar';
import { Sidebar } from './Sidebar';

const folder: TodoFolder = { id: 'folder-study', name: '학업', collapsed: false, displayOrder: 0 };
const todo = (id: string, title: string, completed = false): CalendarItem => ({
  type: 'PERSONAL_TODO', id, title, startsAt: '2026-07-14T00:00:00Z', endsAt: null,
  allDay: true, completed, completedAt: null, color: '#2563EB',
  courseId: null, courseName: null, important: false, folderId: folder.id,
  folderName: folder.name, displayOrder: 0, displayOrderByDate: { '2026-07-14': 0 },
});

it('collapses a todo folder with its remaining count and exposes todos as native drag sources', () => {
  const onUpdateFolder = vi.fn();
  render(<Sidebar folders={[folder]}
    todos={[todo('todo-1', '시험 준비'), todo('todo-2', '완료한 일', true)]}
    onCreateFolder={vi.fn()} onUpdateFolder={onUpdateFolder} onDeleteFolder={vi.fn()} />);

  const dragData = { setData: vi.fn(), effectAllowed: '' };
  fireEvent.dragStart(screen.getByRole('button', { name: '시험 준비 할 일 열기' }), { dataTransfer: dragData });
  expect(dragData.setData).toHaveBeenCalledWith('application/x-serinder-item', 'PERSONAL_TODO:todo-1');

  fireEvent.click(screen.getByRole('button', { name: '학업 폴더 접기' }));
  expect(onUpdateFolder).toHaveBeenCalledWith(folder.id, { collapsed: true });
});

it('creates and renames a top-level todo folder', () => {
  const onCreateFolder = vi.fn().mockResolvedValue(undefined);
  const onUpdateFolder = vi.fn().mockResolvedValue(undefined);
  render(<Sidebar folders={[folder]} todos={[]}
    onCreateFolder={onCreateFolder} onUpdateFolder={onUpdateFolder} onDeleteFolder={vi.fn()} />);

  fireEvent.click(screen.getByRole('button', { name: '일정 또는 폴더 추가하기' }));
  fireEvent.click(screen.getByRole('button', { name: '폴더 생성하기' }));
  fireEvent.change(screen.getByLabelText('새 폴더 이름'), { target: { value: '개인' } });
  fireEvent.submit(screen.getByLabelText('새 폴더 이름').closest('form')!);
  expect(onCreateFolder).toHaveBeenCalledWith('개인');

  fireEvent.click(screen.getByRole('button', { name: '학업 폴더 옵션' }));
  fireEvent.click(screen.getByRole('button', { name: '수정' }));
  fireEvent.change(screen.getByLabelText('학업 폴더 이름'), { target: { value: '전공' } });
  fireEvent.submit(screen.getByLabelText('학업 폴더 이름').closest('form')!);
  expect(onUpdateFolder).toHaveBeenCalledWith(folder.id, { name: '전공' });
});

it('does not mix course filters or course colors into the todo library sidebar', () => {
  render(<Sidebar />);
  expect(screen.queryByRole('heading', { name: '강좌' })).not.toBeInTheDocument();
  expect(document.querySelector('.course-palette')).not.toBeInTheDocument();
});

it('keeps only calendar-specific controls in the contextual sidebar', () => {
  const onCalendarModeChange = vi.fn();
  render(<Sidebar calendarMode="month"
    onCalendarModeChange={onCalendarModeChange} />);

  expect(screen.getByRole('heading', { name: 'Todo 캘린더' })).toBeInTheDocument();
  const help = screen.getByRole('button', { name: 'Todo 캘린더 안내' });
  expect(help).toHaveAttribute('aria-describedby', 'calendar-context-tooltip');
  expect(screen.getByRole('tooltip', { name: 'Todo 캘린더 안내 내용' }))
    .toHaveTextContent('해야할 일정을 Todo로 관리해 보세요.');
  expect(document.querySelector('.context-description')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Serinder AI' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'eCampus 일정 연결' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '검색 자료 가져오기' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'ICS 연동하기' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '모든 일정' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '남은 일정' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '주간 달력' }));
  expect(onCalendarModeChange).toHaveBeenCalledWith('week');
});
