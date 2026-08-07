import { Fragment, useEffect, useRef, useState, type DragEvent, type FormEvent } from 'react';
import { createPortal } from 'react-dom';
import type { CalendarItem, TodoFolder } from '../api/calendar';
import { CALENDAR_DRAG_TYPE, calendarItemKey } from '../todos/todoScheduling';
import { useCardAsDragPreview } from './dragPreview';
import { ArchiveIcon, ChevronIcon, FolderIcon } from './Icons';
import { OverflowTitle } from './OverflowTitle';
import { deadlineLabel } from './deadline';
import { seoulDateKey } from './CalendarBoard';
import { DEFAULT_TODO_SUBJECT } from '../todos/TodoEditor';
import { ImportantBadge } from './DayTodoList';
import { reorderAtInsertionIndex } from './reorderPreview';

interface TodoLibraryProps {
  folders: TodoFolder[];
  items: CalendarItem[];
  onCreateTodo(): void;
  onCreateFolder(name: string): Promise<void> | void;
  onUpdateFolder(id: string, patch: { name?: string; collapsed?: boolean }): Promise<void> | void;
  onDeleteFolder(id: string): Promise<void> | void;
  onSelectItem(item: CalendarItem): void;
  onMove(itemKey: string, folderId: string | null, displayOrder: number): Promise<void> | void;
  onReorderFolders?(folderIds: string[]): Promise<void> | void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
  interactionResetKey?: string;
}

const FOLDER_DRAG_TYPE = 'application/x-serinder-folder';
const LIBRARY_EXPANDED_KEY = 'serinder.todo-library-expanded';

export function TodoLibrary({
  folders, items, onCreateTodo, onCreateFolder, onUpdateFolder, onDeleteFolder, onSelectItem, onMove,
  onReorderFolders, onContextMenu, interactionResetKey,
}: TodoLibraryProps) {
  const libraryRef = useRef<HTMLElement>(null);
  const [expanded, setExpanded] = useState(() => localStorage.getItem(LIBRARY_EXPANDED_KEY) !== 'false');
  const [createMenuOpen, setCreateMenuOpen] = useState(false);
  const [folderMenuId, setFolderMenuId] = useState<string | null>(null);
  const [creatingFolder, setCreatingFolder] = useState(false);
  const [folderName, setFolderName] = useState('');
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [rename, setRename] = useState('');
  const [activeDrop, setActiveDrop] = useState<string | null>(null);
  const [draggedItemKey, setDraggedItemKey] = useState<string | null>(null);
  const [activeItemGap, setActiveItemGap] = useState<string | null>(null);
  const [draggedFolderId, setDraggedFolderId] = useState<string | null>(null);
  const [activeFolderInsertion, setActiveFolderInsertion] = useState<number | null>(null);
  const [folderDeleteRequest, setFolderDeleteRequest] = useState<{
    folder: TodoFolder;
    hasImportedItems: boolean;
  } | null>(null);
  const rootItems = sorted(items.filter((item) => item.folderId === null));
  function closeForms() {
    setCreatingFolder(false);
    setRenamingId(null);
    setCreateMenuOpen(false);
    setFolderMenuId(null);
  }

  function toggleExpanded() {
    const next = !expanded;
    setExpanded(next);
    localStorage.setItem(LIBRARY_EXPANDED_KEY, String(next));
  }

  useEffect(closeForms, [interactionResetKey]);

  useEffect(() => {
    function closeOnOutsidePointer(event: PointerEvent) {
      if (!libraryRef.current?.contains(event.target as Node)) closeForms();
    }
    document.addEventListener('pointerdown', closeOnOutsidePointer);
    return () => document.removeEventListener('pointerdown', closeOnOutsidePointer);
  }, []);

  useEffect(() => {
    const beginItemDrag = (event: globalThis.DragEvent) => {
      const dataTransfer = event.dataTransfer;
      if (!dataTransfer) return;
      const itemKey = typeof dataTransfer.getData === 'function'
        ? dataTransfer.getData(CALENDAR_DRAG_TYPE) : '';
      if (itemKey || Array.from(dataTransfer.types ?? []).includes(CALENDAR_DRAG_TYPE)) {
        setDraggedItemKey(itemKey || 'external-todo');
      }
    };
    const clearDrag = () => {
      setActiveDrop(null);
      setDraggedItemKey(null);
      setActiveItemGap(null);
      setDraggedFolderId(null);
      setActiveFolderInsertion(null);
    };
    document.addEventListener('dragstart', beginItemDrag);
    document.addEventListener('dragend', clearDrag, true);
    document.addEventListener('drop', clearDrag, true);
    return () => {
      document.removeEventListener('dragstart', beginItemDrag);
      document.removeEventListener('dragend', clearDrag, true);
      document.removeEventListener('drop', clearDrag, true);
    };
  }, []);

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
    setActiveItemGap(null);
    setDraggedItemKey(null);
    if (itemKey) void onMove(itemKey, folderId, displayOrder);
  }

  function dropFolder(event: DragEvent, renderedInsertionIndex: number) {
    const draggedId = event.dataTransfer.getData(FOLDER_DRAG_TYPE);
    if (!folders.some((folder) => folder.id === draggedId)) return;
    event.preventDefault();
    event.stopPropagation();
    const ordered = reorderAtInsertionIndex(folders, draggedId, renderedInsertionIndex)
      .map((folder) => folder.id);
    setActiveDrop(null);
    setActiveFolderInsertion(null);
    setDraggedFolderId(null);
    void onReorderFolders?.(ordered);
  }

  return <section ref={libraryRef} className="todo-library" aria-labelledby="todo-library-title">
    <div className="sidebar-section-title">
      <button className="library-section-toggle" type="button" onClick={toggleExpanded}
        aria-expanded={expanded} aria-label={`보관함 ${expanded ? '접기' : '펼치기'}`}>
        <ArchiveIcon /><h2 id="todo-library-title">보관함</h2>
        <ChevronIcon direction={expanded ? 'down' : 'right'} />
      </button>
      {expanded && <div className="todo-library-actions">
        <button type="button" aria-label="보관함에 추가" aria-expanded={createMenuOpen}
          onClick={() => setCreateMenuOpen((value) => !value)}>＋</button>
        {createMenuOpen && <div className="library-create-menu" role="menu">
          <button type="button" onClick={() => { closeForms(); onCreateTodo(); }}>일정 생성하기</button>
          <button type="button" onClick={() => {
            setCreateMenuOpen(false); setCreatingFolder(true); setRenamingId(null);
          }}>폴더 생성하기</button>
        </div>}
      </div>
      }
    </div>

    {expanded && creatingFolder && <form className="library-create-form" onSubmit={submitFolder}>
      <input autoFocus aria-label="새 폴더 이름" maxLength={200} value={folderName}
        placeholder="폴더명" onChange={(event) => setFolderName(event.target.value)} />
      <button type="submit">만들기</button>
    </form>}

    {expanded && <><div className="todo-library-folders">
      {folders.map((folder, folderIndex) => {
        const folderItems = sorted(items.filter((item) => item.folderId === folder.id));
        const remaining = folderItems.filter((item) => !item.completed).length;
        const folderIsSource = draggedFolderId === folder.id;
        return <Fragment key={folder.id}>
          <FolderDropSlot folderName={folder.name} insertionIndex={folderIndex}
            draggedFolderId={draggedFolderId} activeInsertion={activeFolderInsertion}
            onActivate={(insertionIndex) => {
              const sourceIndex = folders.findIndex((candidate) => candidate.id === draggedFolderId);
              setActiveFolderInsertion(sourceIndex >= 0
                && (insertionIndex === sourceIndex || insertionIndex === sourceIndex + 1) ? null : insertionIndex);
            }} onDrop={dropFolder} />
          <section className={`todo-folder${folderIsSource ? ' is-drag-source' : ''}`}
          aria-label={`${folder.name} 폴더에 놓기`}
          data-drop-active={activeDrop === folder.id}
          data-drop-eligible={Boolean(draggedItemKey || draggedFolderId)}
          data-gap-open={activeFolderInsertion === folderIndex || activeFolderInsertion === folderIndex + 1}
          data-gap-placement={activeFolderInsertion === folderIndex
            ? 'before' : activeFolderInsertion === folderIndex + 1 ? 'after' : undefined}
          data-drag-source={folderIsSource}
          onDragEnter={(event) => { event.preventDefault(); setActiveDrop(folder.id); }}
          onDragOver={(event) => {
            event.preventDefault();
            event.dataTransfer.dropEffect = 'move';
            const movingFolder = event.dataTransfer.getData(FOLDER_DRAG_TYPE) || draggedFolderId;
            if (movingFolder && movingFolder !== folder.id) {
              const bounds = event.currentTarget.querySelector<HTMLElement>('.todo-folder-header')
                ?.getBoundingClientRect() ?? event.currentTarget.getBoundingClientRect();
              const insertionIndex = folderIndex + (event.clientY >= bounds.top + bounds.height / 2 ? 1 : 0);
              const sourceIndex = folders.findIndex((candidate) => candidate.id === movingFolder);
              setActiveFolderInsertion(sourceIndex >= 0
                && (insertionIndex === sourceIndex || insertionIndex === sourceIndex + 1) ? null : insertionIndex);
            }
          }}
          onDragLeave={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setActiveDrop(null);
          }}
          onDrop={(event) => {
            if (folders.some((candidate) => candidate.id === event.dataTransfer.getData(FOLDER_DRAG_TYPE))) {
              if (activeFolderInsertion === null) {
                event.preventDefault();
                event.stopPropagation();
                setActiveDrop(null);
                setDraggedFolderId(null);
                return;
              }
              dropFolder(event, activeFolderInsertion);
            }
            else dropInto(event, folder.id, folderItems.length);
          }}>
          <div className="todo-folder-header" draggable
            onDragStart={(event) => {
              event.stopPropagation();
              event.dataTransfer.effectAllowed = 'move';
              event.dataTransfer.setData(FOLDER_DRAG_TYPE, folder.id);
              setDraggedFolderId(folder.id);
            }}
            onDragEnd={() => {
              setActiveDrop(null);
              setDraggedFolderId(null);
              setActiveFolderInsertion(null);
            }}>
            <button type="button" aria-label={`${folder.name} 폴더 ${folder.collapsed ? '펼치기' : '접기'}`}
              aria-expanded={!folder.collapsed}
              title={folder.name}
              onClick={() => void onUpdateFolder(folder.id, { collapsed: !folder.collapsed })}>
              <ChevronIcon direction={folder.collapsed ? 'right' : 'down'} /><FolderIcon />
              <span className="folder-label">{folder.name}</span>
            </button>
            {folder.collapsed && <span className="folder-count"
              aria-label={`${folder.name} 미완료 ${remaining}개`}>{remaining}</span>}
            <div className="folder-overflow-actions">
              <button type="button" aria-label={`${folder.name} 폴더 옵션`} aria-expanded={folderMenuId === folder.id}
                onClick={() => setFolderMenuId((current) => current === folder.id ? null : folder.id)}>•••</button>
              {folderMenuId === folder.id && <div className="folder-overflow-menu" role="menu">
                <button type="button" onClick={() => {
                  setFolderMenuId(null); setRenamingId(folder.id); setRename(folder.name);
                }}>수정</button>
                <button type="button" onClick={() => {
                  setFolderMenuId(null); setFolderDeleteRequest({
                    folder, hasImportedItems: folderItems.some((item) => item.type === 'IMPORTED_EVENT'),
                  });
                }}>삭제</button>
              </div>}
            </div>
          </div>
          {renamingId === folder.id && <form className="library-create-form"
            onSubmit={(event) => submitRename(event, folder)}>
            <input autoFocus aria-label={`${folder.name} 폴더 이름`} maxLength={200} value={rename}
              onChange={(event) => setRename(event.target.value)} />
            <button type="submit">저장</button>
          </form>}
          {!folder.collapsed && (folderItems.length > 0
            ? <TodoCards items={folderItems} folderId={folder.id} onSelect={onSelectItem}
              onContextMenu={onContextMenu} onMove={onMove}
              draggedItemKey={draggedItemKey} onDraggedItemChange={setDraggedItemKey}
              activeGap={activeItemGap} onActiveGapChange={setActiveItemGap} />
            : <p className="empty-folder">이 폴더는 비어 있습니다.</p>)}
          </section>
          {folderIndex === folders.length - 1 && <FolderDropSlot folderName={folder.name}
            insertionIndex={folders.length} after draggedFolderId={draggedFolderId}
            activeInsertion={activeFolderInsertion} onActivate={(insertionIndex) => {
              const sourceIndex = folders.findIndex((candidate) => candidate.id === draggedFolderId);
              setActiveFolderInsertion(sourceIndex >= 0
                && (insertionIndex === sourceIndex || insertionIndex === sourceIndex + 1) ? null : insertionIndex);
            }}
            onDrop={dropFolder} />}
        </Fragment>;
      })}
    </div>
    <div className="todo-library-root" aria-label="최상위 보관함에 놓기"
      data-drop-active={activeDrop === 'root'} data-drop-eligible={Boolean(draggedItemKey)}
      onDragEnter={(event) => { event.preventDefault(); setActiveDrop('root'); }}
      onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setActiveDrop(null);
      }}
      onDrop={(event) => dropInto(event, null, rootItems.length)}>
      <TodoCards items={rootItems} folderId={null} onSelect={onSelectItem}
        onContextMenu={onContextMenu} onMove={onMove}
        draggedItemKey={draggedItemKey} onDraggedItemChange={setDraggedItemKey}
        activeGap={activeItemGap} onActiveGapChange={setActiveItemGap} />
      {items.length === 0
        && <p className="todo-library-empty">
          <span>나중에 정할 Todo를</span>
          <span>여기에 보관해 보세요.</span>
        </p>}
    </div></>}
    {folderDeleteRequest && createPortal(<FolderDeleteDialog
      folder={folderDeleteRequest.folder}
      hasImportedItems={folderDeleteRequest.hasImportedItems}
      onCancel={() => setFolderDeleteRequest(null)}
      onConfirm={async () => {
        await onDeleteFolder(folderDeleteRequest.folder.id);
        setFolderDeleteRequest(null);
      }} />, document.body)}
  </section>;
}

function FolderDropSlot({
  folderName, insertionIndex, after = false, draggedFolderId, activeInsertion, onActivate, onDrop,
}: {
  folderName: string;
  insertionIndex: number;
  after?: boolean;
  draggedFolderId: string | null;
  activeInsertion: number | null;
  onActivate(insertionIndex: number): void;
  onDrop(event: DragEvent, insertionIndex: number): void;
}) {
  const active = activeInsertion === insertionIndex;
  return <div className={`folder-drop-slot${active ? ' is-drop-gap' : ''}`}
    aria-label={`${folderName} 폴더 ${after ? '뒤' : '앞'}에 삽입`}
    data-visible={Boolean(draggedFolderId)} data-gap-open={active}
    onDragEnter={(event) => {
      if (!draggedFolderId && !event.dataTransfer.getData(FOLDER_DRAG_TYPE)) return;
      event.preventDefault();
      event.stopPropagation();
      onActivate(insertionIndex);
    }}
    onDragOver={(event) => {
      event.preventDefault();
      event.stopPropagation();
      event.dataTransfer.dropEffect = 'move';
    }}
    onDrop={(event) => onDrop(event, activeInsertion ?? insertionIndex)}>
    {active && <span>여기에 놓기</span>}
  </div>;
}

function FolderDeleteDialog({
  folder, hasImportedItems, onCancel, onConfirm,
}: {
  folder: TodoFolder;
  hasImportedItems: boolean;
  onCancel(): void;
  onConfirm(): Promise<void>;
}) {
  return <div className="confirm-backdrop" role="presentation" onMouseDown={(event) => {
    if (event.target === event.currentTarget) onCancel();
  }}>
    <section className="delete-confirm" role="dialog" aria-modal="true"
      aria-label={`${folder.name} 폴더 삭제 확인`}>
      <h2>{hasImportedItems ? '폴더를 삭제할 수 없어요' : '폴더를 삭제할까요?'}</h2>
      {hasImportedItems
        ? <><p>집현캠퍼스에 등록되어 있는 일정은 삭제할 수 없어요!</p>
          <p className="delete-confirm-help">폴더에 포함된 Todo를 확인해 주세요</p></>
        : <p><strong>{folder.name}</strong> 폴더 안에 있는 모든 Todo가 삭제됩니다.</p>}
      <div>
        <button className="quiet-button" type="button" onClick={onCancel}>{hasImportedItems ? '확인' : '취소'}</button>
        {!hasImportedItems && <button className="danger-button" type="button"
          onClick={() => void onConfirm()}>폴더 삭제</button>}
      </div>
    </section>
  </div>;
}

function TodoCards({
  items, folderId, onSelect, onContextMenu, onMove, draggedItemKey, onDraggedItemChange,
  activeGap, onActiveGapChange,
}: {
  items: CalendarItem[];
  folderId: string | null;
  onSelect(item: CalendarItem): void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
  onMove(itemKey: string, folderId: string | null, displayOrder: number): Promise<void> | void;
  draggedItemKey: string | null;
  onDraggedItemChange(itemKey: string | null): void;
  activeGap: string | null;
  onActiveGapChange(gap: string | null): void;
}) {
  const activeInsertionRef = useRef<number | null>(null);
  const listRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    if (!draggedItemKey) {
      activeInsertionRef.current = null;
      listRef.current?.style.removeProperty('--library-drag-source-shift');
    }
  }, [draggedItemKey]);

  if (items.length === 0) return null;
  const visibleItems = items.filter((item) => calendarItemKey(item) !== draggedItemKey);
  const draggedIndex = items.findIndex((item) => calendarItemKey(item) === draggedItemKey);

  async function dropAt(event: DragEvent, rawIndex: number) {
    event.preventDefault();
    event.stopPropagation();
    const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedItemKey;
    if (!source) return;
    const orderedKeys = items
      .filter((item) => calendarItemKey(item) !== source)
      .map(calendarItemKey);
    orderedKeys.splice(rawIndex, 0, source);
    activeInsertionRef.current = null;
    onDraggedItemChange(null);
    onActiveGapChange(null);
    await Promise.all(orderedKeys.map((itemKey, displayOrder) =>
      onMove(itemKey, folderId, displayOrder)));
  }

  function activateCardGap(event: DragEvent<HTMLElement>, targetIndex: number) {
    const source = draggedItemKey || event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
    if (!source) return;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = 'move';
    const bounds = event.currentTarget.getBoundingClientRect();
    const insertionIndex = targetIndex
      + (event.clientY < bounds.top + bounds.height / 2 ? 0 : 1);
    activeInsertionRef.current = insertionIndex;
    onActiveGapChange(`${folderId ?? 'root'}:${insertionIndex}`);
  }

  return <ul ref={listRef} className="sidebar-todo-list">
    {items.map((item, index) => {
      const itemKey = calendarItemKey(item);
      const isDragSource = draggedItemKey === itemKey;
      const renderedIndex = index - (draggedIndex >= 0 && draggedIndex < index ? 1 : 0);
      const subject = item.courseName ?? (item.type === 'PERSONAL_TODO' ? DEFAULT_TODO_SUBJECT : null);
      const deadline = deadlineLabel(item.endsAt, seoulDateKey(new Date().toISOString()), item.allDay);
      return <Fragment key={itemKey}>
        <LibraryDropGap folderId={folderId} index={renderedIndex} suppressed={isDragSource}
          label={`${item.title} Todo 앞에 놓기`}
          draggedItemKey={draggedItemKey} activeGap={activeGap}
          onActiveGapChange={(gap) => {
            activeInsertionRef.current = renderedIndex;
            onActiveGapChange(gap);
          }} onDrop={dropAt} />
        <li draggable aria-label={item.title} title={item.title}
          className={isDragSource ? 'is-drag-source' : ''}
          data-drag-source={isDragSource}
          style={{ '--item-color': item.color } as React.CSSProperties}
          onContextMenu={(event) => {
            event.preventDefault();
            onContextMenu?.(item, event.clientX, event.clientY);
          }}
          onDragStart={(event) => {
            useCardAsDragPreview(event, 'sidebar-todo-list');
            const bounds = event.currentTarget.getBoundingClientRect();
            const listStyle = window.getComputedStyle(event.currentTarget.parentElement!);
            const rowGap = Number.parseFloat(listStyle.rowGap || listStyle.gap) || 0;
            listRef.current?.style.setProperty(
              '--library-drag-source-shift',
              `${bounds.height + rowGap}px`,
            );
            event.dataTransfer.effectAllowed = 'move';
            event.dataTransfer.setData(CALENDAR_DRAG_TYPE, itemKey);
            activeInsertionRef.current = null;
            onDraggedItemChange(itemKey);
          }}
          onDragEnd={() => {
            activeInsertionRef.current = null;
            onDraggedItemChange(null);
            onActiveGapChange(null);
          }}
          onDragOver={(event) => activateCardGap(event, renderedIndex)}
          onDrop={(event) => void dropAt(
            event,
            activeInsertionRef.current ?? renderedIndex,
          )}>
          <button type="button" aria-label={`${item.title} 할 일 열기`} onClick={() => onSelect(item)}>
            <span className="library-drag-hint" aria-hidden="true">⠿</span>
            <span className="library-todo-content">
              <OverflowTitle text={item.title} />
              {subject && <OverflowTitle text={subject} className="course-name" />}
              {deadline && <span className="todo-card-meta">
                {deadline && <small className="deadline-status">{deadline}</small>}
              </span>}
            </span>
          </button>
          {item.important && <ImportantBadge />}
        </li>
        {index === items.length - 1
          && <LibraryDropGap folderId={folderId} index={visibleItems.length}
          suppressed={isDragSource}
          label={`${item.title} Todo 뒤에 놓기`} draggedItemKey={draggedItemKey}
          activeGap={activeGap} onActiveGapChange={(gap) => {
            activeInsertionRef.current = visibleItems.length;
            onActiveGapChange(gap);
          }} onDrop={dropAt} />}
      </Fragment>;
    })}
  </ul>;
}

function LibraryDropGap({
  folderId, index, label, draggedItemKey, activeGap, suppressed = false, onActiveGapChange, onDrop,
}: {
  folderId: string | null;
  index: number;
  label: string;
  draggedItemKey: string | null;
  activeGap: string | null;
  suppressed?: boolean;
  onActiveGapChange(gap: string | null): void;
  onDrop(event: DragEvent, index: number): void;
}) {
  const gapKey = `${folderId ?? 'root'}:${index}`;
  const active = !suppressed && activeGap === gapKey;
  return <li className={`library-drop-slot${active ? ' is-drop-gap' : ''}`}
    aria-label={label} data-visible={Boolean(draggedItemKey)}
    data-active={active} data-gap-open={active} data-suppressed={suppressed}
    onDragEnter={(event) => {
      if (suppressed) return;
      if (!draggedItemKey && !event.dataTransfer.getData(CALENDAR_DRAG_TYPE)) return;
      event.preventDefault();
      event.stopPropagation();
      onActiveGapChange(gapKey);
    }}
    onDragOver={(event) => {
      if (suppressed) return;
      event.preventDefault();
      event.stopPropagation();
      event.dataTransfer.dropEffect = 'move';
    }}
    onDrop={(event) => { if (!suppressed) void onDrop(event, index); }}>
    {active && <span>여기에 놓기</span>}
  </li>;
}

function sorted(items: CalendarItem[]) {
  return [...items].sort((left, right) => left.displayOrder - right.displayOrder
    || Number(right.important) - Number(left.important)
    || left.title.localeCompare(right.title, 'ko'));
}
