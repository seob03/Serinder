import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem, TodoFolder } from '../api/calendar';
import { TodoLibrary } from './TodoLibrary';

const folders: TodoFolder[] = [
  { id: 'physics', name: '물리학', collapsed: false, displayOrder: 0 },
  { id: 'economics', name: '경제학', collapsed: true, displayOrder: 1 },
];

function todo(id: string, title: string, folderId: string | null): CalendarItem {
  return {
    type: 'PERSONAL_TODO', id, title, startsAt: '2026-07-14T00:00:00Z', endsAt: null,
    allDay: true, completed: false, completedAt: null, note: null, color: '#2563EB',
    courseId: null, courseName: null, important: false, folderId,
    folderName: folders.find((folder) => folder.id === folderId)?.name ?? null,
    displayOrder: 0, displayOrderByDate: {}, scheduledDate: null, inLibrary: true, userModified: true,
  };
}

it('shows root todos beside folders without an unclassified section', () => {
  render(<TodoLibrary folders={folders}
    items={[todo('root', '루트 Todo', null), todo('wave', '파동 복습', 'physics')]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()} />);

  expect(screen.queryByText('미분류')).not.toBeInTheDocument();
  expect(screen.getByText('루트 Todo')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '루트 Todo 할 일 열기' })
    .querySelector('.overflow-title')).not.toBeNull();
  expect(screen.getByRole('button', { name: '물리학 폴더 접기' })).toHaveAttribute('title', '물리학');
  expect(screen.getByRole('listitem', { name: '루트 Todo' })).toHaveAttribute('draggable', 'true');
  expect(screen.queryByRole('button', { name: '루트 Todo 일정 이동' })).not.toBeInTheDocument();
});

it('uses only the Todo card as the drag preview when dragging its title', () => {
  const setDragImage = vi.fn();
  render(<TodoLibrary folders={[]} items={[todo('root', '루트 Todo', null)]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()} />);

  const card = screen.getByRole('listitem', { name: '루트 Todo' });
  fireEvent.dragStart(screen.getByRole('button', { name: '루트 Todo 할 일 열기' }), {
    dataTransfer: { setData: vi.fn(), setDragImage, effectAllowed: '' },
    clientX: 8,
    clientY: 10,
  });

  expect(setDragImage).toHaveBeenCalledWith(card, expect.any(Number), expect.any(Number));
});

it('creates independent todos and folders with separate actions', () => {
  const onCreateTodo = vi.fn();
  const onCreateFolder = vi.fn();
  render(<TodoLibrary folders={[]} items={[]} onCreateTodo={onCreateTodo}
    onCreateFolder={onCreateFolder} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} />);

  fireEvent.click(screen.getByRole('button', { name: '새 Todo' }));
  expect(screen.getByPlaceholderText('일정 이름')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Todo 제목'), { target: { value: '읽을 논문' } });
  fireEvent.submit(screen.getByLabelText('Todo 제목').closest('form')!);
  expect(onCreateTodo).toHaveBeenCalledWith('읽을 논문');

  fireEvent.click(screen.getByRole('button', { name: '새 Todo 폴더' }));
  expect(screen.getByPlaceholderText('폴더명')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('새 폴더 이름'), { target: { value: '개인' } });
  fireEvent.submit(screen.getByLabelText('새 폴더 이름').closest('form')!);
  expect(onCreateFolder).toHaveBeenCalledWith('개인');
});

it('reorders folders by dragging a folder header onto another folder', () => {
  const onReorderFolders = vi.fn();
  render(<TodoLibrary folders={folders} items={[]} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} onReorderFolders={onReorderFolders} />);
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart(screen.getByRole('button', { name: '경제학 폴더 펼치기' }).parentElement!, { dataTransfer });
  fireEvent.drop(screen.getByLabelText('물리학 폴더에 놓기'), { dataTransfer });
  expect(onReorderFolders).toHaveBeenCalledWith(['economics', 'physics']);
});

it('closes creation forms on outside interaction and view changes', () => {
  const { rerender } = render(<><TodoLibrary folders={[]} items={[]} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} interactionResetKey="month" /><button>바깥</button></>);
  fireEvent.click(screen.getByRole('button', { name: '새 Todo' }));
  fireEvent.pointerDown(screen.getByRole('button', { name: '바깥' }));
  expect(screen.queryByLabelText('Todo 제목')).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '새 Todo 폴더' }));
  rerender(<><TodoLibrary folders={[]} items={[]} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} interactionResetKey="week" /><button>바깥</button></>);
  expect(screen.queryByLabelText('새 폴더 이름')).not.toBeInTheDocument();
});

it('moves whole cards between the root and a folder', () => {
  const onMove = vi.fn();
  const items = [todo('root', '루트 Todo', null), todo('wave', '파동 복습', 'physics')];
  render(<TodoLibrary folders={folders} items={items} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={onMove} />);

  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:root'),
    effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart(screen.getByRole('listitem', { name: '루트 Todo' }), { dataTransfer });
  expect(dataTransfer.setData).toHaveBeenCalledWith(
    'application/x-serinder-item', 'PERSONAL_TODO:root',
  );
  fireEvent.dragOver(screen.getByLabelText('물리학 폴더에 놓기'), { dataTransfer });
  fireEvent.drop(screen.getByLabelText('물리학 폴더에 놓기'), { dataTransfer });
  expect(onMove).toHaveBeenCalledWith('PERSONAL_TODO:root', 'physics', 1);

  dataTransfer.getData.mockReturnValue('PERSONAL_TODO:wave');
  fireEvent.drop(screen.getByLabelText('최상위 보관함에 놓기'), { dataTransfer });
  expect(onMove).toHaveBeenCalledWith('PERSONAL_TODO:wave', null, 1);
});

it('opens a context menu request from a whole library card', () => {
  const onContextMenu = vi.fn();
  const root = todo('root', '루트 Todo', null);
  render(<TodoLibrary folders={[]} items={[root]} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} onContextMenu={onContextMenu} />);

  fireEvent.contextMenu(screen.getByRole('listitem', { name: '루트 Todo' }), { clientX: 15, clientY: 25 });
  expect(onContextMenu).toHaveBeenCalledWith(root, 15, 25);
});
