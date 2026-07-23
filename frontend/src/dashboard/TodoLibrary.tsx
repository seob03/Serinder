import { useState, type DragEvent, type FormEvent } from 'react';
import type { CalendarItem, TodoFolder } from '../api/calendar';
import { CALENDAR_DRAG_TYPE, calendarItemKey } from '../todos/todoScheduling';
import { ChevronIcon, EditIcon, FolderIcon, TrashIcon } from './Icons';

interface TodoLibraryProps {
  folders: TodoFolder[];
  items: CalendarItem[];
  onCreateTodo(title: string): Promise<void> | void;
  onCreateFolder(name: string): Promise<void> | void;
  onUpdateFolder(id: string, patch: { name?: string; collapsed?: boolean }): Promise<void> | void;
  onDeleteFolder(id: string): Promise<void> | void;
  onSelectItem(item: CalendarItem): void;
  onMove(itemKey: string, folderId: string | null, displayOrder: number): Promise<void> | void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
}

export function TodoLibrary({
  folders, items, onCreateTodo, onCreateFolder, onUpdateFolder, onDeleteFolder, onSelectItem, onMove,
  onContextMenu,
}: TodoLibraryProps) {
  const [creatingTodo, setCreatingTodo] = useState(false);
  const [creatingFolder, setCreatingFolder] = useState(false);
  const [todoTitle, setTodoTitle] = useState('');
  const [folderName, setFolderName] = useState('');
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [rename, setRename] = useState('');
  const [activeDrop, setActiveDrop] = useState<string | null>(null);
  const rootItems = sorted(items.filter((item) => item.folderId === null));

  function submitTodo(event: FormEvent) {
    event.preventDefault();
    const title = todoTitle.trim();
    if (!title) return;
    void onCreateTodo(title);
    setTodoTitle('');
    setCreatingTodo(false);
  }

  function submitFolder(event: FormEvent) {
    event.preventDefault();
    const name = folderName.trim();
    if (!name) return;
    void onCreateFolder(name);
    setFolderName('');
    setCreatingFolder(false);
  }

  function submitRename(event: FormEvent, folder: TodoFolder) {
    event.preventDefault();
    const name = rename.trim();
    if (name && name !== folder.name) void onUpdateFolder(folder.id, { name });
    setRenamingId(null);
  }

  function dropInto(event: DragEvent, folderId: string | null, displayOrder: number) {
    event.preventDefault();
    event.stopPropagation();
    const itemKey = event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
    setActiveDrop(null);
    if (itemKey) void onMove(itemKey, folderId, displayOrder);
  }

  return <section className="todo-library" aria-labelledby="todo-library-title">
    <div className="sidebar-section-title">
      <h2 id="todo-library-title">임시 Todo 보관함</h2>
      <div className="todo-library-actions">
        <button type="button" aria-label="새 임시 Todo" title="새 임시 Todo"
          onClick={() => { setCreatingTodo((value) => !value); setCreatingFolder(false); }}>＋ Todo</button>
        <button type="button" aria-label="새 Todo 폴더" title="새 Todo 폴더"
          onClick={() => { setCreatingFolder((value) => !value); setCreatingTodo(false); }}>＋ 폴더</button>
      </div>
    </div>

    {creatingTodo && <form className="library-create-form" onSubmit={submitTodo}>
      <input autoFocus aria-label="임시 Todo 제목" maxLength={200} value={todoTitle}
        placeholder="날짜는 나중에 정해도 돼요" onChange={(event) => setTodoTitle(event.target.value)} />
      <button type="submit">추가</button>
    </form>}
    {creatingFolder && <form className="library-create-form" onSubmit={submitFolder}>
      <input autoFocus aria-label="새 폴더 이름" maxLength={200} value={folderName}
        placeholder="예: 물리학" onChange={(event) => setFolderName(event.target.value)} />
      <button type="submit">만들기</button>
    </form>}

    <div className="todo-library-root" aria-label="최상위 보관함에 놓기"
      data-drop-active={activeDrop === 'root'}
      onDragEnter={(event) => { event.preventDefault(); setActiveDrop('root'); }}
      onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setActiveDrop(null);
      }}
      onDrop={(event) => dropInto(event, null, rootItems.length)}>
      <TodoCards items={rootItems} onSelect={onSelectItem} onContextMenu={onContextMenu} />
      {rootItems.length === 0 && <p className="empty-folder">최상위에 둔 Todo가 없습니다.</p>}
    </div>

    <div className="todo-library-folders">
      {folders.map((folder) => {
        const folderItems = sorted(items.filter((item) => item.folderId === folder.id));
        const remaining = folderItems.filter((item) => !item.completed).length;
        return <section className="todo-folder" key={folder.id}
          aria-label={`${folder.name} 폴더에 놓기`}
          data-drop-active={activeDrop === folder.id}
          onDragEnter={(event) => { event.preventDefault(); setActiveDrop(folder.id); }}
          onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }}
          onDragLeave={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setActiveDrop(null);
          }}
          onDrop={(event) => dropInto(event, folder.id, folderItems.length)}>
          <div className="todo-folder-header">
            <button type="button" aria-label={`${folder.name} 폴더 ${folder.collapsed ? '펼치기' : '접기'}`}
              aria-expanded={!folder.collapsed}
              title={folder.name}
              onClick={() => void onUpdateFolder(folder.id, { collapsed: !folder.collapsed })}>
              <ChevronIcon direction={folder.collapsed ? 'right' : 'down'} /><FolderIcon />
              <span className="folder-label">{folder.name}</span>
            </button>
            {folder.collapsed && <span className="folder-count"
              aria-label={`${folder.name} 미완료 ${remaining}개`}>{remaining}</span>}
            <button type="button" aria-label={`${folder.name} 폴더 이름 변경`}
              title="이름 변경" onClick={() => { setRenamingId(folder.id); setRename(folder.name); }}><EditIcon /></button>
            <button type="button" aria-label={`${folder.name} 폴더 삭제`}
              title="폴더 삭제" onClick={() => void onDeleteFolder(folder.id)}><TrashIcon /></button>
          </div>
          {renamingId === folder.id && <form className="library-create-form"
            onSubmit={(event) => submitRename(event, folder)}>
            <input autoFocus aria-label={`${folder.name} 폴더 이름`} maxLength={200} value={rename}
              onChange={(event) => setRename(event.target.value)} />
            <button type="submit">저장</button>
          </form>}
          {!folder.collapsed && (folderItems.length > 0
            ? <TodoCards items={folderItems} onSelect={onSelectItem} onContextMenu={onContextMenu} />
            : <p className="empty-folder">이 폴더는 비어 있습니다.</p>)}
        </section>;
      })}
    </div>
  </section>;
}

function TodoCards({ items, onSelect, onContextMenu }: {
  items: CalendarItem[];
  onSelect(item: CalendarItem): void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
}) {
  if (items.length === 0) return null;
  return <ul className="sidebar-todo-list">
    {items.map((item) => <li key={calendarItemKey(item)} draggable aria-label={item.title} title={item.title}
      style={{ '--item-color': item.color } as React.CSSProperties}
      onContextMenu={(event) => {
        if (item.type !== 'PERSONAL_TODO') return;
        event.preventDefault();
        onContextMenu?.(item, event.clientX, event.clientY);
      }}
      onDragStart={(event) => {
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData(CALENDAR_DRAG_TYPE, calendarItemKey(item));
      }}>
      <button type="button" aria-label={`${item.title} 할 일 열기`} onClick={() => onSelect(item)}>
        <span className="library-drag-hint" aria-hidden="true">⠿</span>
        <span>{item.important && <span aria-label="중요">★ </span>}{item.title}</span>
      </button>
    </li>)}
  </ul>;
}

function sorted(items: CalendarItem[]) {
  return [...items].sort((left, right) => left.displayOrder - right.displayOrder
    || Number(right.important) - Number(left.important)
    || left.title.localeCompare(right.title, 'ko'));
}
