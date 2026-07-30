import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem, TodoFolder } from '../api/calendar';
import { Sidebar } from './Sidebar';

const folder: TodoFolder = { id: 'folder-study', name: '학업', collapsed: false, displayOrder: 0 };
const todo = (id: string, title: string, completed = false): CalendarItem => ({
  type: 'PERSONAL_TODO', id, title, startsAt: '2026-07-14T00:00:00Z', endsAt: null,
  allDay: true, completed, completedAt: null, note: null, color: '#2563EB',
  courseId: null, courseName: null, important: false, folderId: folder.id,
  folderName: folder.name, displayOrder: 0, displayOrderByDate: { '2026-07-14': 0 },
});

it('collapses a todo folder with its remaining count and exposes todos as native drag sources', () => {
  const onUpdateFolder = vi.fn();
  render(<Sidebar view="all" onView={vi.fn()} folders={[folder]}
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
  render(<Sidebar view="all" onView={vi.fn()} folders={[folder]} todos={[]}
    onCreateFolder={onCreateFolder} onUpdateFolder={onUpdateFolder} onDeleteFolder={vi.fn()} />);

  fireEvent.click(screen.getByRole('button', { name: '새 Todo 폴더' }));
  fireEvent.change(screen.getByLabelText('새 폴더 이름'), { target: { value: '개인' } });
  fireEvent.submit(screen.getByLabelText('새 폴더 이름').closest('form')!);
  expect(onCreateFolder).toHaveBeenCalledWith('개인');

  fireEvent.click(screen.getByRole('button', { name: '학업 폴더 이름 변경' }));
  fireEvent.change(screen.getByLabelText('학업 폴더 이름'), { target: { value: '전공' } });
  fireEvent.submit(screen.getByLabelText('학업 폴더 이름').closest('form')!);
  expect(onUpdateFolder).toHaveBeenCalledWith(folder.id, { name: '전공' });
});

it('does not mix course filters or course colors into the todo library sidebar', () => {
  render(<Sidebar view="all" onView={vi.fn()} />);
  expect(screen.queryByRole('heading', { name: '강좌' })).not.toBeInTheDocument();
  expect(document.querySelector('.course-palette')).not.toBeInTheDocument();
});

it('opens calendar integration from the sidebar footer', () => {
  const onOpenIntegration = vi.fn();
  render(<Sidebar view="all" onView={vi.fn()} onOpenIntegration={onOpenIntegration} />);

  const button = screen.getByRole('button', { name: 'ICS 연동하기' });
  expect(button.closest('footer')).toHaveClass('sidebar-footer');
  fireEvent.click(button);
  expect(onOpenIntegration).toHaveBeenCalledTimes(1);
});

it('opens eCampus sync above the ICS integration launcher', () => {
  const onOpenEcampusSync = vi.fn();
  render(<Sidebar view="all" onView={vi.fn()}
    onOpenEcampusSync={onOpenEcampusSync} onOpenIntegration={vi.fn()} />);

  const ecampus = screen.getByRole('button', { name: 'eCampus 동기화' });
  const ics = screen.getByRole('button', { name: 'ICS 연동하기' });
  expect(ecampus.compareDocumentPosition(ics) & Node.DOCUMENT_POSITION_FOLLOWING)
    .toBeTruthy();
  expect(screen.getByText('일정과 검색 자료 가져오기')).toBeInTheDocument();

  fireEvent.click(ecampus);
  expect(onOpenEcampusSync).toHaveBeenCalledTimes(1);
});

it('opens Serinder AI from the sidebar footer', () => {
  const onOpenAi = vi.fn();
  render(<Sidebar view="all" onView={vi.fn()} onOpenAi={onOpenAi} />);

  const button = screen.getByRole('button', { name: 'Serinder AI' });
  expect(button.closest('footer')).toHaveClass('sidebar-footer');
  expect(screen.getByText('동기화한 학습 자료에 질문하기')).toBeInTheDocument();

  fireEvent.click(button);
  expect(onOpenAi).toHaveBeenCalledTimes(1);
});
