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
import {
  createTodoInsertionLayout,
  createTodoTransformPreview,
  renderedInsertionAtPointer,
} from './todoTransformPreview';

interface TodoLibraryProps {
  folders: TodoFolder[];
  items: CalendarItem[];
  onCreateTodo(): void;
  onCreateFolder(name: string): Promise<void> | void;
  onUpdateFolder(id: string, patch: { name?: string; collapsed?: boolean }): Promise<void> | void;
  onDeleteFolder(id: string): Promise<void> | void;
  onSelectItem(item: CalendarItem): void;
  onMove(itemKey: string, folderId: string | null, displayOrder: number): Promise<void> | void;
  onReorderItems?(folderId: string | null, itemKeys: string[]): Promise<void> | void;
  onReorderFolders?(folderIds: string[]): Promise<void> | void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
  interactionResetKey?: string;
}

const FOLDER_DRAG_TYPE = 'application/x-serinder-folder';
const LIBRARY_EXPANDED_KEY = 'serinder.todo-library-expanded';

export function TodoLibrary({
  folders, items, onCreateTodo, onCreateFolder, onUpdateFolder, onDeleteFolder, onSelectItem, onMove,
  onReorderFolders, onReorderItems, onContextMenu, interactionResetKey,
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
  const folderSurfaceRef = useRef<HTMLDivElement>(null);
  const folderDraggedIdRef = useRef<string | null>(null);
  const folderActiveInsertionRef = useRef<number | null>(null);
  const [folderDragLayout, setFolderDragLayout] = useState<{
    cardHeight: number;
    cardDistance: number;
    insertionTops: number[];
  } | null>(null);
  const folderDragLayoutRef = useRef<typeof folderDragLayout>(null);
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

  function folderSourceIndex(folderId = folderDraggedIdRef.current) {
    return folderId ? folders.findIndex((folder) => folder.id === folderId) : -1;
  }

  function measureFolderDragLayout(sourceIndex = folderSourceIndex()) {
    const surface = folderSurfaceRef.current;
    const cards = Array.from(surface?.querySelectorAll<HTMLElement>('[data-folder-card="true"]') ?? []);
    const bounds = cards.map((card) => card.getBoundingClientRect());
    const surfaceTop = surface?.getBoundingClientRect().top ?? 0;
    const fallbackHeight = bounds.find((bound) => bound.height > 0)?.height ?? 48;
    const tops = cards.map((card, index) => (
      index === 0 || card.offsetTop > 0 ? card.offsetTop : bounds[index].top - surfaceTop
    ));
    const heights = cards.map((card, index) => bounds[index].height || card.offsetHeight || fallbackHeight);
    const insertionLayout = createTodoInsertionLayout(tops, heights, sourceIndex);
    const layout = {
      cardHeight: insertionLayout.sourceHeight,
      cardDistance: insertionLayout.sourceDistance,
      insertionTops: insertionLayout.insertionTops,
    };
    folderDragLayoutRef.current = layout;
    setFolderDragLayout(layout);
    return layout;
  }

  function setFolderInsertion(insertionIndex: number | null, sourceIndex = folderSourceIndex()) {
    const normalized = insertionIndex !== null && sourceIndex >= 0
      && (insertionIndex === sourceIndex || insertionIndex === sourceIndex + 1)
      ? sourceIndex + 1 : insertionIndex;
    if (folderActiveInsertionRef.current === normalized) return;
    folderActiveInsertionRef.current = normalized;
    setActiveFolderInsertion(normalized);
  }

  function folderInsertionAtPointer(pointerY: number) {
    const surface = folderSurfaceRef.current;
    if (!surface) return null;
    const sourceIndex = folderSourceIndex();
    const layout = folderDragLayoutRef.current ?? measureFolderDragLayout(sourceIndex);
    return renderedInsertionAtPointer(
      pointerY, surface.getBoundingClientRect().top, layout.insertionTops, layout.cardHeight, sourceIndex,
    );
  }

  useEffect(() => {
    const trackFolderPointer = (event: globalThis.DragEvent) => {
      if (!folderDraggedIdRef.current || !folderSurfaceRef.current) return;
      if (event.clientX === 0 && event.clientY === 0) return;
      const bounds = folderSurfaceRef.current.getBoundingClientRect();
      const inside = event.clientX >= bounds.left && event.clientX <= bounds.right
        && event.clientY >= bounds.top && event.clientY <= bounds.bottom;
      if (!inside) {
        if (folderActiveInsertionRef.current !== null) setFolderInsertion(null);
        return;
      }
      const insertionIndex = folderInsertionAtPointer(event.clientY);
      if (insertionIndex !== null) setFolderInsertion(insertionIndex);
    };
    document.addEventListener('drag', trackFolderPointer, true);
    return () => document.removeEventListener('drag', trackFolderPointer, true);
  }, [folders]);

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
      folderDraggedIdRef.current = null;
      folderActiveInsertionRef.current = null;
      folderDragLayoutRef.current = null;
      setFolderDragLayout(null);
      setActiveFolderInsertion(null);
    };
    const clearDropTargetOutsideLibrary = (event: globalThis.DragEvent) => {
      if (libraryRef.current?.contains(event.target as Node | null)) return;
      setActiveDrop(null);
      setActiveItemGap(null);
    };
    document.addEventListener('dragstart', beginItemDrag);
    document.addEventListener('dragover', clearDropTargetOutsideLibrary, true);
    document.addEventListener('dragend', clearDrag, true);
    // Let the React drop target commit the move before the document-level cleanup runs.
    document.addEventListener('drop', clearDrag);
    return () => {
      document.removeEventListener('dragstart', beginItemDrag);
      document.removeEventListener('dragover', clearDropTargetOutsideLibrary, true);
      document.removeEventListener('dragend', clearDrag, true);
      document.removeEventListener('drop', clearDrag);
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
    setFolderInsertion(null);
    folderDraggedIdRef.current = null;
    folderDragLayoutRef.current = null;
    setFolderDragLayout(null);
    setDraggedFolderId(null);
    void onReorderFolders?.(ordered);
  }

  const folderSourceIndexValue = folderSourceIndex();
  const folderPreview = folderDragLayout && folderSourceIndexValue >= 0 && activeFolderInsertion !== null
    ? createTodoTransformPreview(
      folders.length, folderSourceIndexValue, activeFolderInsertion, folderDragLayout.cardDistance,
    ) : null;
  const folderIndicatorTop = folderPreview
    ? folderDragLayout?.insertionTops[folderPreview.destinationIndex] ?? 0
    : folderDragLayout && activeFolderInsertion !== null
      ? folderDragLayout.insertionTops[activeFolderInsertion] ?? folderDragLayout.insertionTops.at(-1) ?? 0
      : 0;

  return <section ref={libraryRef} className="todo-library" aria-labelledby="todo-library-title">
    <div className="sidebar-section-title">
      <button className="library-section-toggle" type="button" onClick={toggleExpanded}
        aria-expanded={expanded} aria-label={`보관함 ${expanded ? '접기' : '펼치기'}`}>
        <ArchiveIcon /><h2 id="todo-library-title">보관함</h2>
        <ChevronIcon direction={expanded ? 'down' : 'right'} />
      </button>
    </div>

    {expanded && creatingFolder && <form className="library-create-form" onSubmit={submitFolder}>
      <input autoFocus aria-label="새 폴더 이름" maxLength={200} value={folderName}
        placeholder="폴더명" onChange={(event) => setFolderName(event.target.value)} />
      <button type="submit">만들기</button>
    </form>}

    {expanded && <><div ref={folderSurfaceRef} className="todo-library-folders"
      data-dragging-folder={Boolean(draggedFolderId)}
      onDragOver={(event) => {
        const source = event.dataTransfer.getData(FOLDER_DRAG_TYPE) || folderDraggedIdRef.current;
        if (!source || !folders.some((folder) => folder.id === source)) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = 'move';
      }}
      onDrop={(event) => {
        const source = event.dataTransfer.getData(FOLDER_DRAG_TYPE) || folderDraggedIdRef.current;
        const insertionIndex = folderActiveInsertionRef.current;
        if (!source || !folders.some((folder) => folder.id === source) || insertionIndex === null) return;
        dropFolder(event, insertionIndex);
      }}
      style={folderDragLayout === null ? undefined : {
        '--drag-card-height': `${folderDragLayout.cardHeight}px`,
      } as React.CSSProperties}>
      {folders.map((folder, folderIndex) => {
        const folderItems = sorted(items.filter((item) => item.folderId === folder.id));
        const remaining = folderItems.filter((item) => !item.completed).length;
        const folderIsSource = draggedFolderId === folder.id;
        return <Fragment key={folder.id}>
          <FolderDropSlot folderName={folder.name} insertionIndex={folderIndex}
            draggedFolderId={draggedFolderId} activeInsertion={activeFolderInsertion}
            indicatorTop={folderIndicatorTop} onActivate={setFolderInsertion} onDrop={dropFolder} />
          <section className={`todo-folder${folderIsSource ? ' is-drag-source' : ''}`}
            aria-label={`${folder.name} 폴더에 놓기`}
            data-folder-card="true"
            data-menu-open={folderMenuId === folder.id}
            data-drop-active={activeDrop === folder.id}
            data-drop-eligible={Boolean(draggedItemKey || draggedFolderId)}
            data-gap-open={activeFolderInsertion === folderIndex || activeFolderInsertion === folderIndex + 1}
            data-gap-placement={activeFolderInsertion === folderIndex
              ? 'before' : activeFolderInsertion === folderIndex + 1 ? 'after' : undefined}
            data-drag-source={folderIsSource}
            data-preview-shift={folderPreview?.shifts[folderIndex] ?? 0}
            style={{ '--preview-shift': `${folderPreview?.shifts[folderIndex] ?? 0}px` } as React.CSSProperties}
            onDragEnter={(event) => { event.preventDefault(); setActiveDrop(folder.id); }}
            onDragOver={(event) => {
              event.preventDefault();
              event.dataTransfer.dropEffect = 'move';
              const movingFolder = event.dataTransfer.getData(FOLDER_DRAG_TYPE) || draggedFolderId;
              if (movingFolder && movingFolder !== folder.id) {
                const bounds = event.currentTarget.querySelector<HTMLElement>('.todo-folder-header')
                  ?.getBoundingClientRect() ?? event.currentTarget.getBoundingClientRect();
                const sourceIndex = folders.findIndex((candidate) => candidate.id === movingFolder);
                const insertionIndex = sourceIndex >= 0
                  ? folderIndex + (folderIndex > sourceIndex ? 1 : 0)
                  : folderIndex + (event.clientY >= bounds.top + bounds.height / 2 ? 1 : 0);
                setFolderInsertion(insertionIndex, sourceIndex);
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
                  folderDraggedIdRef.current = null;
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
                folderDraggedIdRef.current = folder.id;
                measureFolderDragLayout(folderIndex);
                setFolderInsertion(folderIndex + 1, folderIndex);
                setDraggedFolderId(folder.id);
              }}
              onDragEnd={() => {
                setActiveDrop(null);
                folderDraggedIdRef.current = null;
                folderActiveInsertionRef.current = null;
                folderDragLayoutRef.current = null;
                setFolderDragLayout(null);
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
                onContextMenu={onContextMenu} onMove={onMove} onReorderItems={onReorderItems}
                onDropTargetClear={() => setActiveDrop(null)}
                draggedItemKey={draggedItemKey} onDraggedItemChange={setDraggedItemKey}
                activeGap={activeItemGap} onActiveGapChange={setActiveItemGap} />
              : null)}
          </section>
          {folderIndex === folders.length - 1 && <FolderDropSlot folderName={folder.name}
            insertionIndex={folders.length} after draggedFolderId={draggedFolderId}
            activeInsertion={activeFolderInsertion} indicatorTop={folderIndicatorTop}
            onActivate={setFolderInsertion}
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
          onContextMenu={onContextMenu} onMove={onMove} onReorderItems={onReorderItems}
          onDropTargetClear={() => setActiveDrop(null)}
          draggedItemKey={draggedItemKey} onDraggedItemChange={setDraggedItemKey}
          activeGap={activeItemGap} onActiveGapChange={setActiveItemGap} />
        {rootItems.length === 0
          && <p className="todo-library-empty">
            <span>나중에 정할 일정을</span>
            <span>여기로 드래그 하거나 추가해 보세요.</span>
          </p>}
        <div className="library-add-control">
          <button className="library-add-card" type="button" aria-label="일정 또는 폴더 추가하기"
            aria-expanded={createMenuOpen} onClick={() => setCreateMenuOpen((value) => !value)}>
            <span className="library-add-card-symbol" aria-hidden="true">＋</span>
            <span>일정 또는 폴더 추가하기</span>
          </button>
          {createMenuOpen && <div className="library-create-menu library-add-card-menu" role="menu">
            <button type="button" onClick={() => { closeForms(); onCreateTodo(); }}>일정 생성하기</button>
            <button type="button" onClick={() => {
              setCreateMenuOpen(false); setCreatingFolder(true); setRenamingId(null);
            }}>폴더 생성하기</button>
          </div>}
        </div>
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
  folderName, insertionIndex, after = false, draggedFolderId, activeInsertion, indicatorTop = 0,
  onActivate, onDrop,
}: {
  folderName: string;
  insertionIndex: number;
  after?: boolean;
  draggedFolderId: string | null;
  activeInsertion: number | null;
  indicatorTop?: number;
  onActivate(insertionIndex: number): void;
  onDrop(event: DragEvent, insertionIndex: number): void;
}) {
  const active = activeInsertion === insertionIndex;
  return <div className={`folder-drop-slot${active ? ' is-drop-gap' : ''}`}
    aria-label={`${folderName} 폴더 ${after ? '뒤' : '앞'}에 삽입`}
    data-visible={Boolean(draggedFolderId)} data-gap-open={active}
    style={active ? { '--drop-indicator-top': `${indicatorTop}px` } as React.CSSProperties : undefined}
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
  items, folderId, onSelect, onContextMenu, onMove, onReorderItems, draggedItemKey, onDraggedItemChange,
  activeGap, onActiveGapChange, onDropTargetClear,
}: {
  items: CalendarItem[];
  folderId: string | null;
  onSelect(item: CalendarItem): void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
  onMove(itemKey: string, folderId: string | null, displayOrder: number): Promise<void> | void;
  onReorderItems?(folderId: string | null, itemKeys: string[]): Promise<void> | void;
  onDropTargetClear(): void;
  draggedItemKey: string | null;
  onDraggedItemChange(itemKey: string | null): void;
  activeGap: string | null;
  onActiveGapChange(gap: string | null): void;
}) {
  const surfaceRef = useRef<HTMLUListElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const [dragLayout, setDragLayout] = useState<{
    cardHeight: number;
    cardDistance: number;
    insertionTops: number[];
  } | null>(null);
  const dragLayoutRef = useRef<typeof dragLayout>(null);
  const draggedKeyRef = useRef<string | null>(null);
  const orderedKeysRef = useRef<string[]>([]);
  const [activeInsertion, setActiveInsertionState] = useState<number | null>(null);
  const activeInsertionRef = useRef<number | null>(null);
  const orderedKeys = items.map(calendarItemKey);
  orderedKeysRef.current = orderedKeys;
  const draggedIndex = draggedItemKey ? orderedKeys.indexOf(draggedItemKey) : -1;
  const reorderingWithinList = draggedIndex >= 0;
  const preview = dragLayout && draggedIndex >= 0 && activeInsertion !== null
    ? createTodoTransformPreview(items.length, draggedIndex, activeInsertion, dragLayout.cardDistance)
    : null;
  const indicatorTop = preview
    ? dragLayout?.insertionTops[preview.destinationIndex] ?? 0
    : dragLayout && activeInsertion !== null
      ? dragLayout.insertionTops[activeInsertion] ?? dragLayout.insertionTops.at(-1) ?? 0
      : 0;

  useEffect(() => {
    if (!draggedItemKey) {
      activeInsertionRef.current = null;
      draggedKeyRef.current = null;
      dragLayoutRef.current = null;
      setDragLayout(null);
      setActiveInsertionState(null);
    }
  }, [draggedItemKey]);

  function sourceIndexFor(itemKey: string | null) {
    return itemKey ? orderedKeysRef.current.indexOf(itemKey) : -1;
  }

  function measureDragLayout(sourceIndex = sourceIndexFor(draggedKeyRef.current)) {
    const list = listRef.current;
    const cards = Array.from(list?.querySelectorAll<HTMLElement>('[data-library-card="true"]') ?? []);
    const bounds = cards.map((card) => card.getBoundingClientRect());
    const listTop = list?.getBoundingClientRect().top ?? 0;
    const fallbackHeight = bounds.find((bound) => bound.height > 0)?.height ?? 48;
    const cardTops = cards.map((card, index) => (
      index === 0 || card.offsetTop > 0 ? card.offsetTop : bounds[index].top - listTop
    ));
    const cardHeights = cards.map((card, index) => bounds[index].height || card.offsetHeight || fallbackHeight);
    const insertionLayout = createTodoInsertionLayout(cardTops, cardHeights, sourceIndex);
    const layout = {
      cardHeight: insertionLayout.sourceHeight,
      cardDistance: insertionLayout.sourceDistance,
      insertionTops: insertionLayout.insertionTops,
    };
    dragLayoutRef.current = layout;
    setDragLayout(layout);
    return layout;
  }

  function setActiveInsertion(insertionIndex: number | null, sourceIndex = sourceIndexFor(draggedKeyRef.current)) {
    const normalized = insertionIndex !== null && sourceIndex >= 0
      && (insertionIndex === sourceIndex || insertionIndex === sourceIndex + 1)
      ? sourceIndex + 1 : insertionIndex;
    if (activeInsertionRef.current === normalized) return;
    activeInsertionRef.current = normalized;
    setActiveInsertionState(normalized);
    onActiveGapChange(normalized === null ? null : `${folderId ?? 'root'}:${normalized}`);
  }

  function insertionAtPointer(pointerY: number, itemKey = draggedKeyRef.current) {
    const list = listRef.current;
    if (!list) return null;
    const sourceIndex = sourceIndexFor(itemKey);
    const layout = dragLayoutRef.current ?? measureDragLayout(sourceIndex);
    return renderedInsertionAtPointer(
      pointerY, list.getBoundingClientRect().top, layout.insertionTops, layout.cardHeight, sourceIndex,
    );
  }

  function trackDragPointer(event: { clientX: number; clientY: number }) {
    const source = draggedKeyRef.current;
    if (!source || sourceIndexFor(source) < 0 || !surfaceRef.current || !listRef.current) return;
    if (event.clientX === 0 && event.clientY === 0) return;
    const bounds = surfaceRef.current.getBoundingClientRect();
    const inside = event.clientX >= bounds.left && event.clientX <= bounds.right
      && event.clientY >= bounds.top && event.clientY <= bounds.bottom;
    if (!inside) {
      if (activeInsertionRef.current !== null) setActiveInsertion(null);
      return;
    }
    const insertionIndex = insertionAtPointer(event.clientY);
    if (insertionIndex !== null) setActiveInsertion(insertionIndex);
  }

  useEffect(() => {
    document.addEventListener('drag', trackDragPointer as unknown as EventListener, true);
    return () => document.removeEventListener('drag', trackDragPointer as unknown as EventListener, true);
  }, []);

  if (items.length === 0) return null;

  async function dropAt(event: DragEvent, rawIndex: number) {
    event.preventDefault();
    event.stopPropagation();
    onDropTargetClear();
    const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedItemKey;
    if (!source) return;
    const sourceIndex = items.findIndex((item) => calendarItemKey(item) === source);
    const visibleInsertionIndex = Math.max(0, Math.min(
      items.length - (sourceIndex >= 0 ? 1 : 0),
      rawIndex - (sourceIndex >= 0 && sourceIndex < rawIndex ? 1 : 0),
    ));
    const nextKeys = items
      .filter((item) => calendarItemKey(item) !== source)
      .map(calendarItemKey);
    nextKeys.splice(visibleInsertionIndex, 0, source);
    setActiveInsertion(null);
    dragLayoutRef.current = null;
    setDragLayout(null);
    onDraggedItemChange(null);
    if (onReorderItems) {
      await onReorderItems(folderId, nextKeys);
      return;
    }
    await onMove(source, folderId, visibleInsertionIndex);
  }

  return <ul ref={(node) => { listRef.current = node; surfaceRef.current = node; }} className="sidebar-todo-list"
    data-dragging={reorderingWithinList}
    onDrag={trackDragPointer}
    onDragOver={(event) => {
      const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKeyRef.current;
      if (!source || !orderedKeysRef.current.includes(source)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = 'move';
    }}
    onDrop={(event) => {
      const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKeyRef.current;
      const insertionIndex = activeInsertionRef.current;
      if (!source || !orderedKeysRef.current.includes(source) || insertionIndex === null) return;
      void dropAt(event, insertionIndex);
    }}
    style={dragLayout === null ? undefined : { '--drag-card-height': `${dragLayout.cardHeight}px` } as React.CSSProperties}>
    {items.map((item, index) => {
      const itemKey = calendarItemKey(item);
      const isDragSource = draggedItemKey === itemKey;
      const renderedIndex = index;
      const subject = item.courseName ?? (item.type === 'PERSONAL_TODO' ? DEFAULT_TODO_SUBJECT : null);
      const deadline = deadlineLabel(item.endsAt, seoulDateKey(new Date().toISOString()), item.allDay);
      return <Fragment key={itemKey}>
        <LibraryDropGap folderId={folderId} index={renderedIndex} suppressed={activeInsertion !== renderedIndex}
          label={`${item.title} Todo 앞에 놓기`}
          draggedItemKey={draggedItemKey} reorderEnabled={reorderingWithinList}
          activeGap={activeGap} indicatorTop={indicatorTop}
          onActiveGapChange={() => setActiveInsertion(renderedIndex)} onDrop={dropAt} />
        <li draggable aria-label={item.title} title={item.title}
          className={isDragSource ? 'is-drag-source' : ''}
          data-drag-source={isDragSource}
          data-library-card="true"
          data-library-index={renderedIndex}
          data-preview-shift={preview?.shifts[index] ?? 0}
          style={{
            '--item-color': item.color,
            '--preview-shift': `${preview?.shifts[index] ?? 0}px`,
          } as React.CSSProperties}
          onContextMenu={(event) => {
            event.preventDefault();
            onContextMenu?.(item, event.clientX, event.clientY);
          }}
          onDragStart={(event) => {
            useCardAsDragPreview(event, 'sidebar-todo-list');
            event.dataTransfer.effectAllowed = 'move';
            event.dataTransfer.setData(CALENDAR_DRAG_TYPE, itemKey);
            draggedKeyRef.current = itemKey;
            measureDragLayout(index);
            setActiveInsertion(index + 1, index);
            onDraggedItemChange(itemKey);
          }}
          onDragEnd={() => {
            setActiveInsertion(null);
            dragLayoutRef.current = null;
            setDragLayout(null);
            draggedKeyRef.current = null;
            onDraggedItemChange(null);
          }}
          onDragOver={(event) => {
            event.preventDefault();
            event.dataTransfer.dropEffect = 'move';
            const bounds = event.currentTarget.getBoundingClientRect();
            const sourceIndex = sourceIndexFor(draggedKeyRef.current ?? draggedItemKey);
            const insertionIndex = sourceIndex >= 0
              ? renderedIndex + (renderedIndex > sourceIndex ? 1 : 0)
              : renderedIndex + (event.clientY < bounds.top + bounds.height / 2 ? 0 : 1);
            if (insertionIndex !== null) setActiveInsertion(insertionIndex);
          }}
          onDrop={(event) => void dropAt(event, activeInsertionRef.current ?? renderedIndex)}>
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
          && <LibraryDropGap folderId={folderId} index={items.length}
            suppressed={activeInsertion !== items.length}
            label={`${item.title} Todo 뒤에 놓기`} draggedItemKey={draggedItemKey}
            reorderEnabled={reorderingWithinList}
            activeGap={activeGap} indicatorTop={indicatorTop}
            onActiveGapChange={() => setActiveInsertion(items.length)} onDrop={dropAt} />}
      </Fragment>;
    })}
  </ul>;
}

function LibraryDropGap({
  folderId, index, label, draggedItemKey, activeGap, suppressed = false, indicatorTop = 0,
  reorderEnabled, onActiveGapChange, onDrop,
}: {
  folderId: string | null;
  index: number;
  label: string;
  draggedItemKey: string | null;
  reorderEnabled: boolean;
  activeGap: string | null;
  suppressed?: boolean;
  indicatorTop?: number;
  onActiveGapChange(gap: string | null): void;
  onDrop(event: DragEvent, index: number): void;
}) {
  const gapKey = `${folderId ?? 'root'}:${index}`;
  const active = reorderEnabled && !suppressed && activeGap === gapKey;
  return <li className={`library-drop-slot${active ? ' is-drop-gap' : ''}`}
    aria-label={label} data-visible={Boolean(draggedItemKey && reorderEnabled)}
    data-active={active} data-gap-open={active} data-suppressed={suppressed}
    style={active ? { '--drop-indicator-top': `${indicatorTop}px` } as React.CSSProperties : undefined}
    onDragEnter={(event) => {
      if (!reorderEnabled) return;
      if (!draggedItemKey && !event.dataTransfer.getData(CALENDAR_DRAG_TYPE)) return;
      event.preventDefault();
      event.stopPropagation();
      onActiveGapChange(gapKey);
    }}
    onDragOver={(event) => {
      if (!reorderEnabled) return;
      event.preventDefault();
      event.stopPropagation();
      event.dataTransfer.dropEffect = 'move';
    }}
    onDrop={(event) => { if (reorderEnabled && !suppressed) void onDrop(event, index); }}>
    {active && <span>여기에 놓기</span>}
  </li>;
}

function sorted(items: CalendarItem[]) {
  return [...items].sort((left, right) => left.displayOrder - right.displayOrder
    || Number(right.important) - Number(left.important)
    || left.title.localeCompare(right.title, 'ko'));
}
