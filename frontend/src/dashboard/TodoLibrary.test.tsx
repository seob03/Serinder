import { act, createEvent, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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
    allDay: true, completed: false, completedAt: null, color: '#2563EB',
    courseId: null, courseName: null, important: false, folderId,
    folderName: folders.find((folder) => folder.id === folderId)?.name ?? null,
    displayOrder: 0, displayOrderByDate: {}, scheduledDate: null, inLibrary: true, userModified: true,
  };
}

function imported(id: string, title: string, folderId: string): CalendarItem {
  return {
    ...todo(id, title, folderId),
    type: 'IMPORTED_EVENT',
    courseId: 'course-1',
    courseName: '자료구조',
    userModified: false,
  };
}

it('collapses the whole archive and remembers the state', () => {
  localStorage.removeItem('serinder.todo-library-expanded');
  const props = {
    folders, items: [todo('root', '루트 Todo', null)], onCreateTodo: vi.fn(),
    onCreateFolder: vi.fn(), onUpdateFolder: vi.fn(), onDeleteFolder: vi.fn(),
    onSelectItem: vi.fn(), onMove: vi.fn(),
  };
  const { unmount } = render(<TodoLibrary {...props} />);
  fireEvent.click(screen.getByRole('button', { name: '보관함 접기' }));
  expect(screen.queryByText('루트 Todo')).not.toBeInTheDocument();
  expect(localStorage.getItem('serinder.todo-library-expanded')).toBe('false');
  unmount();
  render(<TodoLibrary {...props} />);
  expect(screen.getByRole('button', { name: '보관함 펼치기' })).toBeInTheDocument();
  localStorage.removeItem('serinder.todo-library-expanded');
});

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
  const folder = screen.getByLabelText('물리학 폴더에 놓기');
  const root = screen.getByLabelText('최상위 보관함에 놓기');
  expect(folder.compareDocumentPosition(root) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

it('uses only the Todo card as the drag preview when dragging its title', () => {
  let previewContext = '';
  let removePreview: FrameRequestCallback | undefined;
  const animationFrame = vi.spyOn(window, 'requestAnimationFrame')
    .mockImplementation((callback) => { removePreview = callback; return 1; });
  const setDragImage = vi.fn((preview: HTMLElement) => {
    previewContext = preview.parentElement?.className ?? '';
  });
  render(<TodoLibrary folders={[]} items={[{ ...todo('root', '루트 Todo', null), important: true }]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()} />);

  const card = screen.getByRole('listitem', { name: '루트 Todo' });
  vi.spyOn(card, 'getBoundingClientRect').mockReturnValue({
    top: 20, bottom: 68, left: 10, right: 210, width: 200, height: 48, x: 10, y: 20, toJSON: () => ({}),
  });
  fireEvent.dragStart(screen.getByRole('button', { name: '루트 Todo 할 일 열기' }), {
    dataTransfer: { setData: vi.fn(), setDragImage, effectAllowed: '' },
    clientX: 38,
    clientY: 32,
  });

  const preview = setDragImage.mock.calls[0][0] as HTMLElement;
  expect(preview).not.toBe(card);
  expect(preview).toHaveClass('todo-drag-preview-card');
  expect(preview.querySelector('.important-badge')).not.toBeNull();
  expect(preview).toHaveStyle({ width: '200px', height: '48px', overflow: 'hidden' });
  expect(previewContext).toContain('todo-drag-preview-host sidebar-todo-list');
  expect(setDragImage).toHaveBeenCalledWith(preview, 20, 20);
  expect(preview).toBeInTheDocument();
  removePreview?.(0);
  expect(preview).not.toBeInTheDocument();
  animationFrame.mockRestore();
});

it('creates todos and folders from one add menu', () => {
  const onCreateTodo = vi.fn();
  const onCreateFolder = vi.fn();
  render(<TodoLibrary folders={[]} items={[]} onCreateTodo={onCreateTodo}
    onCreateFolder={onCreateFolder} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} />);

  fireEvent.click(screen.getByRole('button', { name: '일정 또는 폴더 추가하기' }));
  fireEvent.click(screen.getByRole('button', { name: '일정 생성하기' }));
  expect(onCreateTodo).toHaveBeenCalledOnce();
  expect(screen.queryByPlaceholderText('일정 이름')).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '일정 또는 폴더 추가하기' }));
  fireEvent.click(screen.getByRole('button', { name: '폴더 생성하기' }));
  expect(screen.getByPlaceholderText('폴더명')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('새 폴더 이름'), { target: { value: '개인' } });
  fireEvent.submit(screen.getByLabelText('새 폴더 이름').closest('form')!);
  expect(onCreateFolder).toHaveBeenCalledWith('개인');
});

it('warns before deleting a folder and confirms that its todos are deleted too', async () => {
  const onDeleteFolder = vi.fn().mockResolvedValue(undefined);
  const { rerender } = render(<TodoLibrary folders={folders} items={[todo('wave', '파동 복습', 'physics')]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={onDeleteFolder} onSelectItem={vi.fn()} onMove={vi.fn()} />);

  fireEvent.click(screen.getByRole('button', { name: '물리학 폴더 옵션' }));
  fireEvent.click(screen.getByRole('button', { name: '삭제' }));
  const dialog = screen.getByRole('dialog', { name: '물리학 폴더 삭제 확인' });
  expect(within(dialog).getByText(/폴더 안에 있는 모든 Todo가 삭제됩니다/)).toBeInTheDocument();
  expect(onDeleteFolder).not.toHaveBeenCalled();

  rerender(<TodoLibrary folders={[]} items={[]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={onDeleteFolder} onSelectItem={vi.fn()} onMove={vi.fn()} />);
  expect(screen.getByRole('dialog', { name: '물리학 폴더 삭제 확인' })).toBeInTheDocument();

  fireEvent.click(within(dialog).getByRole('button', { name: '폴더 삭제' }));
  await waitFor(() => expect(onDeleteFolder).toHaveBeenCalledWith('physics'));
});

it('blocks folder deletion while it contains an imported campus event', () => {
  const onDeleteFolder = vi.fn();
  render(<TodoLibrary folders={folders} items={[imported('event-1', '가져온 강의', 'physics')]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={onDeleteFolder} onSelectItem={vi.fn()} onMove={vi.fn()} />);

  expect(screen.queryByText('자료구조')).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '물리학 폴더 옵션' }));
  fireEvent.click(screen.getByRole('button', { name: '삭제' }));
  const dialog = screen.getByRole('dialog', { name: '물리학 폴더 삭제 확인' });
  expect(within(dialog).getByText('집현캠퍼스에 등록되어 있는 일정은 삭제할 수 없어요!')).toBeInTheDocument();
  expect(within(dialog).getByText('폴더에 포함된 Todo를 확인해 주세요')).toHaveClass('delete-confirm-help');
  expect(within(dialog).queryByRole('button', { name: '폴더 삭제' })).not.toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole('button', { name: '확인' }));
  expect(onDeleteFolder).not.toHaveBeenCalled();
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
  const source = screen.getByRole('button', { name: '경제학 폴더 펼치기' }).closest('.todo-folder')!;
  const target = screen.getByLabelText('물리학 폴더에 놓기');
  fireEvent.dragStart(screen.getByRole('button', { name: '경제학 폴더 펼치기' }).parentElement!, { dataTransfer });
  expect(source).toHaveAttribute('data-drag-source', 'true');
  fireEvent.dragOver(target, { dataTransfer, clientY: 0 });
  expect(target).toHaveAttribute('data-gap-open', 'true');
  expect(target).toHaveAttribute('data-gap-placement', 'before');
  expect(screen.getAllByLabelText(/폴더에 놓기$/).map((entry) => entry.getAttribute('aria-label')))
    .toEqual(['물리학 폴더에 놓기', '경제학 폴더에 놓기']);
  fireEvent.drop(target, { dataTransfer });
  expect(onReorderFolders).toHaveBeenCalledWith(['economics', 'physics']);
  expect(target).toHaveAttribute('data-gap-open', 'false');
});

it('reorders folders through explicit before and after insertion slots', () => {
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
  const slot = screen.getByLabelText('물리학 폴더 앞에 삽입');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-gap-open', 'true');
  fireEvent.drop(slot, { dataTransfer });
  expect(onReorderFolders).toHaveBeenCalledWith(['economics', 'physics']);
});

it('closes creation forms on outside interaction and view changes', () => {
  const { rerender } = render(<><TodoLibrary folders={[]} items={[]} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} interactionResetKey="month" /><button>바깥</button></>);
  fireEvent.click(screen.getByRole('button', { name: '일정 또는 폴더 추가하기' }));
  fireEvent.click(screen.getByRole('button', { name: '폴더 생성하기' }));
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

it('reorders root Todo cards with a responsive insertion gap and clears drag state', () => {
  const onMove = vi.fn();
  const onReorderItems = vi.fn();
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodoLibrary folders={[]} items={[
    { ...todo('first', '첫 번째', null), displayOrder: 0 },
    { ...todo('second', '두 번째', null), displayOrder: 1 },
  ]} onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={onMove}
    onReorderItems={onReorderItems} />);

  const source = screen.getByRole('listitem', { name: '첫 번째' });
  fireEvent.dragStart(source, { dataTransfer });
  expect(source).toHaveClass('is-drag-source');
  expect(source).toHaveAttribute('data-drag-source', 'true');

  const slot = screen.getByLabelText('두 번째 Todo 뒤에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveClass('is-drop-gap');
  expect(slot).toHaveAttribute('data-gap-open', 'true');
  fireEvent.drop(slot, { dataTransfer });
  expect(onReorderItems).toHaveBeenCalledOnce();
  expect(onReorderItems).toHaveBeenCalledWith(
    null, ['PERSONAL_TODO:second', 'PERSONAL_TODO:first'],
  );
  expect(onMove).not.toHaveBeenCalled();
  expect(source).toHaveAttribute('data-drag-source', 'false');
  expect(slot).toHaveAttribute('data-gap-open', 'false');
});

it('keeps drag DOM stable while suppressing the source slot so following cards can fill its place', () => {
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodoLibrary folders={[]} items={[
    { ...todo('first', '첫 번째', null), displayOrder: 0 },
    { ...todo('second', '두 번째', null), displayOrder: 1 },
    { ...todo('third', '세 번째', null), displayOrder: 2 },
  ]} onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()} />);

  const source = screen.getByRole('listitem', { name: '두 번째' });
  fireEvent.dragStart(source, { dataTransfer });

  expect(source).toHaveClass('is-drag-source');
  expect(screen.getByLabelText('두 번째 Todo 앞에 놓기')).toHaveAttribute('data-suppressed', 'true');
  expect(screen.getAllByRole('listitem').filter((item) => item.classList.contains('library-drop-slot'))
    .map((item) => item.getAttribute('aria-label')))
    .toEqual(['첫 번째 Todo 앞에 놓기', '두 번째 Todo 앞에 놓기', '세 번째 Todo 앞에 놓기', '세 번째 Todo 뒤에 놓기']);
});

it('moves downward as soon as the pointer enters the next Todo card', () => {
  const onMove = vi.fn();
  const onReorderItems = vi.fn();
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodoLibrary folders={[]} items={[
    { ...todo('first', '첫 번째', null), displayOrder: 0 },
    { ...todo('second', '두 번째', null), displayOrder: 1 },
  ]} onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={onMove}
    onReorderItems={onReorderItems} />);

  const source = screen.getByRole('listitem', { name: '첫 번째' });
  const target = screen.getByRole('listitem', { name: '두 번째' });
  vi.spyOn(target, 'getBoundingClientRect').mockReturnValue({
    top: 100, bottom: 180, left: 0, right: 240, width: 240, height: 80, x: 0, y: 100, toJSON: () => ({}),
  });
  fireEvent.dragStart(source, { dataTransfer });

  act(() => {
    const lowerHalf = createEvent.dragOver(target, { dataTransfer });
    Object.defineProperty(lowerHalf, 'clientY', { value: 101 });
    fireEvent(target, lowerHalf);
    fireEvent.drop(target, { dataTransfer });
  });

  expect(onReorderItems).toHaveBeenCalledWith(
    null, ['PERSONAL_TODO:second', 'PERSONAL_TODO:first'],
  );
  expect(onMove).not.toHaveBeenCalled();
});

it('keeps the chosen Todo insertion while the user pauses before dropping', () => {
  const onReorderItems = vi.fn();
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodoLibrary folders={[]} items={[
    { ...todo('first', '첫 번째', null), displayOrder: 0 },
    { ...todo('second', '두 번째', null), displayOrder: 1 },
    { ...todo('third', '세 번째', null), displayOrder: 2 },
  ]} onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()}
    onReorderItems={onReorderItems} />);

  const source = screen.getByRole('listitem', { name: '두 번째' });
  const target = screen.getByRole('listitem', { name: '세 번째' });
  fireEvent.dragStart(source, { dataTransfer });
  fireEvent.dragOver(target, { dataTransfer, clientX: 100, clientY: 100 });

  // Native drag events can report (0, 0) while the pointer is held still.
  // That transient event must not erase the insertion selected by dragOver.
  const pausedDrag = createEvent.drag(document, { dataTransfer });
  Object.defineProperty(pausedDrag, 'clientX', { value: 0 });
  Object.defineProperty(pausedDrag, 'clientY', { value: 0 });
  fireEvent(document, pausedDrag);
  fireEvent.drop(target, { dataTransfer });

  expect(onReorderItems).toHaveBeenCalledWith(
    null, ['PERSONAL_TODO:first', 'PERSONAL_TODO:third', 'PERSONAL_TODO:second'],
  );
});

it('commits the chosen Todo insertion when a slow drag drops on the stable list surface', () => {
  const onMove = vi.fn();
  const onReorderItems = vi.fn();
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodoLibrary folders={[]} items={[
    { ...todo('first', '첫 번째', null), displayOrder: 0 },
    { ...todo('second', '두 번째', null), displayOrder: 1 },
    { ...todo('third', '세 번째', null), displayOrder: 2 },
  ]} onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={onMove}
    onReorderItems={onReorderItems} />);

  const source = screen.getByRole('listitem', { name: '두 번째' });
  const target = screen.getByRole('listitem', { name: '세 번째' });
  const list = screen.getByLabelText('최상위 보관함에 놓기').querySelector('ul')!;
  fireEvent.dragStart(source, { dataTransfer });
  fireEvent.dragOver(target, { dataTransfer, clientX: 100, clientY: 100 });

  // A transformed preview can move the card out from under the pointer while it is held.
  // The browser then dispatches drop to the stable list instead of the original card.
  fireEvent.drop(list, { dataTransfer });

  expect(onReorderItems).toHaveBeenCalledWith(
    null, ['PERSONAL_TODO:first', 'PERSONAL_TODO:third', 'PERSONAL_TODO:second'],
  );
  expect(onMove).not.toHaveBeenCalled();
});

it('moves upward as soon as the pointer enters the previous Todo card', () => {
  const onMove = vi.fn();
  const onReorderItems = vi.fn();
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodoLibrary folders={[]} items={[
    { ...todo('first', '첫 번째', null), displayOrder: 0 },
    { ...todo('second', '두 번째', null), displayOrder: 1 },
  ]} onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={onMove}
    onReorderItems={onReorderItems} />);

  const source = screen.getByRole('listitem', { name: '두 번째' });
  const target = screen.getByRole('listitem', { name: '첫 번째' });
  vi.spyOn(target, 'getBoundingClientRect').mockReturnValue({
    top: 100, bottom: 180, left: 0, right: 240, width: 240, height: 80, x: 0, y: 100, toJSON: () => ({}),
  });
  fireEvent.dragStart(source, { dataTransfer });

  act(() => {
    const upperHalf = createEvent.dragOver(target, { dataTransfer });
    Object.defineProperty(upperHalf, 'clientY', { value: 179 });
    fireEvent(target, upperHalf);
    fireEvent.drop(target, { dataTransfer });
  });

  expect(onReorderItems).toHaveBeenCalledWith(
    null, ['PERSONAL_TODO:second', 'PERSONAL_TODO:first'],
  );
  expect(onMove).not.toHaveBeenCalled();
});

it('moves a folder downward as soon as the pointer enters the next folder', () => {
  const onReorderFolders = vi.fn();
  const threeFolders = [...folders, { id: 'chemistry', name: '화학', collapsed: false, displayOrder: 2 }];
  render(<TodoLibrary folders={threeFolders} items={[todo('wave', '파동 복습', 'physics')]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()}
    onReorderFolders={onReorderFolders} />);
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  const target = screen.getByLabelText('화학 폴더에 놓기');

  fireEvent.dragStart(screen.getByRole('button', { name: '경제학 폴더 펼치기' }).parentElement!, { dataTransfer });
  vi.spyOn(target.querySelector<HTMLElement>('.todo-folder-header')!, 'getBoundingClientRect').mockReturnValue({
    top: 0, bottom: 40, left: 0, right: 200, width: 200, height: 40, x: 0, y: 0, toJSON: () => ({}),
  });
  const dragOver = new MouseEvent('dragover', { bubbles: true, clientY: 1 });
  Object.defineProperty(dragOver, 'dataTransfer', { value: dataTransfer });
  fireEvent(target, dragOver);

  expect(target).toHaveAttribute('data-gap-placement', 'after');
  fireEvent.drop(target, { dataTransfer });
  expect(onReorderFolders).toHaveBeenCalledWith(['physics', 'chemistry', 'economics']);
});

it('keeps the entered folder boundary active without waiting for its midpoint', () => {
  render(<TodoLibrary folders={folders} items={[]} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} onReorderFolders={vi.fn()} />);
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn(), effectAllowed: '', dropEffect: '',
  };
  const source = screen.getByRole('button', { name: '경제학 폴더 펼치기' }).parentElement!;
  const targetBounds = {
    top: 0, bottom: 40, left: 0, right: 200, width: 200, height: 40, x: 0, y: 0, toJSON: () => ({}),
  };
  const target = screen.getByLabelText('물리학 폴더에 놓기');
  vi.spyOn(target.querySelector<HTMLElement>('.todo-folder-header')!, 'getBoundingClientRect').mockReturnValue(targetBounds);

  fireEvent.dragStart(source, { dataTransfer });
  const firstDragOver = createEvent.dragOver(target, { dataTransfer });
  Object.defineProperty(firstDragOver, 'clientY', { value: 10 });
  fireEvent(target, firstDragOver);
  expect(target).toHaveAttribute('data-gap-placement', 'before');

  const movedTarget = screen.getByLabelText('물리학 폴더에 놓기');
  vi.spyOn(movedTarget.querySelector<HTMLElement>('.todo-folder-header')!, 'getBoundingClientRect').mockReturnValue(targetBounds);
  const secondDragOver = createEvent.dragOver(movedTarget, { dataTransfer });
  Object.defineProperty(secondDragOver, 'clientY', { value: 30 });
  fireEvent(movedTarget, secondDragOver);
  expect(movedTarget).toHaveAttribute('data-gap-placement', 'before');
});

it('keeps the chosen folder insertion while the user pauses before dropping', () => {
  const onReorderFolders = vi.fn();
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodoLibrary folders={folders} items={[]} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} onReorderFolders={onReorderFolders} />);

  const source = screen.getByRole('button', { name: '경제학 폴더 펼치기' }).parentElement!;
  const target = screen.getByLabelText('물리학 폴더에 놓기');
  fireEvent.dragStart(source, { dataTransfer });
  fireEvent.dragOver(target, { dataTransfer, clientX: 100, clientY: 10 });
  const pausedDrag = createEvent.drag(document, { dataTransfer });
  Object.defineProperty(pausedDrag, 'clientX', { value: 0 });
  Object.defineProperty(pausedDrag, 'clientY', { value: 0 });
  fireEvent(document, pausedDrag);
  fireEvent.drop(target, { dataTransfer });

  expect(onReorderFolders).toHaveBeenCalledWith(['economics', 'physics']);
});

it('commits the chosen folder insertion when a slow drag drops on the stable folder surface', () => {
  const onReorderFolders = vi.fn();
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodoLibrary folders={folders} items={[]} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} onReorderFolders={onReorderFolders} />);

  const source = screen.getByRole('button', { name: '경제학 폴더 펼치기' }).parentElement!;
  const target = screen.getByLabelText('물리학 폴더에 놓기');
  const surface = target.parentElement!;
  fireEvent.dragStart(source, { dataTransfer });
  fireEvent.dragOver(target, { dataTransfer, clientX: 100, clientY: 10 });
  fireEvent.drop(surface, { dataTransfer });

  expect(onReorderFolders).toHaveBeenCalledWith(['economics', 'physics']);
});

it('exposes the library as an eligible destination for a calendar card dragged from outside', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:external'),
    types: ['application/x-serinder-item'], effectAllowed: '', dropEffect: '',
  };
  render(<><button draggable>외부 일정</button><TodoLibrary folders={[]} items={[todo('root', '루트', null)]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()} /></>);

  fireEvent.dragStart(screen.getByRole('button', { name: '외부 일정' }), { dataTransfer });
  expect(screen.getByLabelText('최상위 보관함에 놓기')).toHaveAttribute('data-drop-eligible', 'true');
});

it('clears the library target highlight when the dragged Todo moves to Today', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:external'),
    types: ['application/x-serinder-item'], effectAllowed: '', dropEffect: '',
  };
  render(<><button draggable>보관함 밖 일정</button><div aria-label="오늘 할 일 드롭 영역" />
    <TodoLibrary folders={[]} items={[todo('root', '루트', null)]}
      onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
      onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()} /></>);

  fireEvent.dragStart(screen.getByRole('button', { name: '보관함 밖 일정' }), { dataTransfer });
  const library = screen.getByLabelText('최상위 보관함에 놓기');
  fireEvent.dragEnter(library, { dataTransfer });
  expect(library).toHaveAttribute('data-drop-active', 'true');

  fireEvent.dragOver(screen.getByLabelText('오늘 할 일 드롭 영역'), { dataTransfer });
  expect(library).toHaveAttribute('data-drop-active', 'false');
});

it('clears the root target highlight after dropping onto an existing Todo card', async () => {
  const onMove = vi.fn().mockResolvedValue(undefined);
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:external'),
    types: ['application/x-serinder-item'], effectAllowed: '', dropEffect: '',
  };
  render(<><button draggable>보관함 밖 일정</button><TodoLibrary folders={[]}
    items={[todo('root', '루트 Todo', null)]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={onMove} /></>);

  fireEvent.dragStart(screen.getByRole('button', { name: '보관함 밖 일정' }), { dataTransfer });
  const library = screen.getByLabelText('최상위 보관함에 놓기');
  fireEvent.dragEnter(library, { dataTransfer });
  expect(library).toHaveAttribute('data-drop-active', 'true');

  fireEvent.drop(screen.getByRole('listitem', { name: '루트 Todo' }), { dataTransfer });

  await waitFor(() => expect(library).toHaveAttribute('data-drop-active', 'false'));
  expect(onMove).toHaveBeenCalledWith('PERSONAL_TODO:external', null, 0);
});

it('hides exact insertion guides and appends an external Todo to the root library', () => {
  const onMove = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:external'),
    types: ['application/x-serinder-item'], effectAllowed: '', dropEffect: '',
  };
  render(<><button draggable>외부 일정</button><TodoLibrary folders={folders}
    items={[todo('root', '루트 Todo', null), todo('wave', '파동 복습', 'physics')]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={onMove} /></>);

  fireEvent.dragStart(screen.getByRole('button', { name: '외부 일정' }), { dataTransfer });
  const slot = screen.getByLabelText('루트 Todo Todo 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(screen.queryByText('여기에 놓기')).not.toBeInTheDocument();

  fireEvent.drop(screen.getByLabelText('최상위 보관함에 놓기'), { dataTransfer });
  expect(onMove).toHaveBeenCalledWith('PERSONAL_TODO:external', null, 1);
});

it('appends an external Todo to the end of the dropped folder', () => {
  const onMove = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:external'),
    types: ['application/x-serinder-item'], effectAllowed: '', dropEffect: '',
  };
  render(<><button draggable>외부 일정</button><TodoLibrary folders={folders}
    items={[todo('wave', '파동 복습', 'physics')]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={onMove} /></>);

  fireEvent.dragStart(screen.getByRole('button', { name: '외부 일정' }), { dataTransfer });
  fireEvent.drop(screen.getByLabelText('물리학 폴더에 놓기'), { dataTransfer });
  expect(onMove).toHaveBeenCalledWith('PERSONAL_TODO:external', 'physics', 1);
});

it('shows importance in the library metadata without prefixing the title', () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2030-07-14T03:00:00Z'));
  render(<TodoLibrary folders={[]} items={[{
    ...todo('important', '시험 준비', null),
    important: true,
    endsAt: '2030-07-18T15:00:00Z',
  }]} onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()} />);

  const card = screen.getByRole('button', { name: '시험 준비 할 일 열기' });
  const cardItem = screen.getByRole('listitem', { name: '시험 준비' });
  expect(card.querySelector('.overflow-title')).toHaveTextContent('시험 준비');
  expect(card.querySelector('.overflow-title')).not.toHaveTextContent('★');
  const metadata = within(cardItem).getByText('중요').parentElement;
  expect(metadata).toHaveClass('todo-card-meta');
  expect(within(metadata as HTMLElement).getByLabelText('중요 일정')).toHaveClass('important-badge');
  vi.useRealTimers();
});

it('does not show helper copy when the library has no todos', () => {
  render(<TodoLibrary folders={folders} items={[]} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} />);
  expect(screen.getByLabelText('최상위 보관함에 놓기'))
    .not.toHaveTextContent('나중에 정할 일정');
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

it('does not show root helper copy when only a folder contains todos', () => {
  render(<TodoLibrary folders={folders} items={[todo('nested', '폴더 안 Todo', 'physics')]}
    onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()} />);

  expect(screen.getByLabelText('최상위 보관함에 놓기'))
    .not.toHaveTextContent('나중에 정할 일정');
  expect(screen.queryByText('이 폴더는 비어 있습니다.')).not.toBeInTheDocument();
});

it('renders archive add cards inside the list instead of a header-only plus button', () => {
  render(<TodoLibrary folders={[]} items={[]} onCreateTodo={vi.fn()}
    onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()} onDeleteFolder={vi.fn()}
    onSelectItem={vi.fn()} onMove={vi.fn()} />);

  expect(screen.getByRole('button', { name: '일정 또는 폴더 추가하기' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '보관함에 추가' })).not.toBeInTheDocument();
});

it('uses the same pointer-tracked preview for archive cards as the daily todo list', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    types: ['application/x-serinder-item'], effectAllowed: '', dropEffect: '',
  };
  render(<TodoLibrary folders={[]} items={[
    { ...todo('first', '첫 번째', null), displayOrder: 0 },
    { ...todo('second', '두 번째', null), displayOrder: 1 },
    { ...todo('third', '세 번째', null), displayOrder: 2 },
  ]} onCreateTodo={vi.fn()} onCreateFolder={vi.fn()} onUpdateFolder={vi.fn()}
    onDeleteFolder={vi.fn()} onSelectItem={vi.fn()} onMove={vi.fn()} />);

  const cards = screen.getAllByRole('listitem').filter((item) => !item.classList.contains('library-drop-slot'));
  cards.forEach((card, index) => {
    vi.spyOn(card, 'getBoundingClientRect').mockReturnValue({
      top: index * 60, bottom: index * 60 + 48, left: 0, right: 240, width: 240, height: 48,
      x: 0, y: index * 60, toJSON: () => ({}),
    });
    Object.defineProperty(card, 'offsetTop', { configurable: true, value: index * 60 });
    Object.defineProperty(card, 'offsetHeight', { configurable: true, value: 48 });
  });
  const list = cards[0].parentElement!;
  vi.spyOn(list, 'getBoundingClientRect').mockReturnValue({
    top: 0, bottom: 180, left: 0, right: 240, width: 240, height: 180,
    x: 0, y: 0, toJSON: () => ({}),
  });

  fireEvent.dragStart(cards[0], { dataTransfer });
  const drag = createEvent.drag(list, { dataTransfer });
  Object.defineProperty(drag, 'clientX', { value: 120 });
  Object.defineProperty(drag, 'clientY', { value: 125 });
  fireEvent(list, drag);

  expect(cards[0]).toHaveAttribute('data-drag-source', 'true');
  expect(cards[1]).toHaveAttribute('data-preview-shift');
  expect(cards[2]).toHaveAttribute('data-preview-shift');
  expect(screen.getByLabelText('세 번째 Todo 뒤에 놓기')).toHaveAttribute('data-gap-open', 'true');
});
