import { Fragment, useEffect, useRef, useState, type DragEvent } from 'react';
import type { CalendarItem } from '../api/calendar';
import {
  CALENDAR_DRAG_TYPE, calendarItemKey, sortItemsForDate,
} from '../todos/todoScheduling';
import { seoulDateKey } from './calendarDates';
import { deadlineLabel } from './deadline';
import { useCardAsDragPreview } from './dragPreview';
import { OverflowTitle } from './OverflowTitle';
import { visibleCourseName } from './courseLabel';
import {
  createTodoInsertionLayout,
  createTodoTransformPreview,
  renderedInsertionAtPointer,
} from './todoTransformPreview';

export interface DayTodoListProps {
  date: string;
  items: CalendarItem[];
  onToggle(item: CalendarItem): void;
  onSelect(item: CalendarItem): void;
  onDropItem?(itemKey: string): void;
  onReorder?(draggedKey: string, insertionIndex: number): void;
  draggedItemKey?: string | null;
  onDraggedItemChange?(itemKey: string | null): void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
  className?: string;
}

export function DayTodoList(props: DayTodoListProps) {
  const [localDraggedKey, setLocalDraggedKey] = useState<string | null>(null);
  const draggedKey = props.draggedItemKey === undefined ? localDraggedKey : props.draggedItemKey;
  const surfaceRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const [dragLayout, setDragLayout] = useState<{
    cardHeight: number;
    cardDistance: number;
    insertionTops: number[];
  } | null>(null);
  const dragLayoutRef = useRef<typeof dragLayout>(null);
  const draggedKeyRef = useRef<string | null>(null);
  const dragPointerOffsetRef = useRef<{ x: number; y: number } | null>(null);
  const orderedKeysRef = useRef<string[]>([]);
  const [activeSlot, setActiveSlot] = useState<number | null>(null);
  const [externalDropActive, setExternalDropActive] = useState(false);
  const activeSlotRef = useRef<number | null>(null);
  const onDraggedItemChangeRef = useRef(props.onDraggedItemChange);
  const ordered = sortItemsForDate(props.items, props.date);
  const draggedIndex = draggedKey
    ? ordered.findIndex((item) => calendarItemKey(item) === draggedKey)
    : -1;
  const reorderingWithinList = draggedIndex >= 0;
  orderedKeysRef.current = ordered.map(calendarItemKey);
  if (draggedKey) draggedKeyRef.current = draggedKey;
  const preview = dragLayout && draggedIndex >= 0 && activeSlot !== null
    ? createTodoTransformPreview(
      ordered.length, draggedIndex, activeSlot, dragLayout.cardDistance,
    )
    : null;
  const indicatorTop = preview
    ? dragLayout?.insertionTops[preview.destinationIndex] ?? 0
    : dragLayout && activeSlot !== null
      ? dragLayout.insertionTops[activeSlot] ?? dragLayout.insertionTops.at(-1) ?? 0
      : 0;

  function measureDragLayout(sourceIndex = sourceIndexFor(draggedKeyRef.current)) {
    const list = listRef.current;
    const cards = Array.from(list?.querySelectorAll<HTMLElement>('.today-item') ?? []);
    const bounds = cards.map((card) => card.getBoundingClientRect());
    const listTop = list?.getBoundingClientRect().top ?? 0;
    const fallbackHeight = bounds.find((bound) => bound.height > 0)?.height ?? 68;
    const cardTops = cards.map((card, index) => (
      index === 0 || card.offsetTop > 0 ? card.offsetTop : bounds[index].top - listTop
    ));
    const cardHeights = cards.map((card, index) => (
      bounds[index].height || card.offsetHeight || fallbackHeight
    ));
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

  function sourceIndexFor(itemKey: string | null) {
    return itemKey ? orderedKeysRef.current.indexOf(itemKey) : -1;
  }

  function setActiveInsertion(
    insertionIndex: number | null,
    sourceIndex = sourceIndexFor(draggedKeyRef.current),
  ) {
    const normalized = insertionIndex !== null
      && sourceIndex >= 0
      && (insertionIndex === sourceIndex || insertionIndex === sourceIndex + 1)
      ? sourceIndex + 1
      : insertionIndex;
    if (activeSlotRef.current === normalized) return;
    activeSlotRef.current = normalized;
    setActiveSlot(normalized);
  }

  function insertionAtPointer(pointerY: number, itemKey = draggedKeyRef.current) {
    const list = listRef.current;
    if (!list) return null;
    const sourceIndex = sourceIndexFor(itemKey);
    const layout = dragLayoutRef.current ?? measureDragLayout(sourceIndex);
    return renderedInsertionAtPointer(
      pointerY,
      list.getBoundingClientRect().top,
      layout.insertionTops,
      layout.cardHeight,
      sourceIndex,
    );
  }

  useEffect(() => {
    onDraggedItemChangeRef.current = props.onDraggedItemChange;
  }, [props.onDraggedItemChange]);

  useEffect(() => {
    if (props.draggedItemKey === null) setActiveInsertion(null);
  }, [props.draggedItemKey]);

  useEffect(() => {
    const clearDragState = () => {
      setLocalDraggedKey(null);
      setDragLayout(null);
      setExternalDropActive(false);
      onDraggedItemChangeRef.current?.(null);
      setActiveSlot(null);
      queueMicrotask(() => {
        activeSlotRef.current = null;
        dragLayoutRef.current = null;
        draggedKeyRef.current = null;
        dragPointerOffsetRef.current = null;
      });
    };
    const trackDragPointer = (event: globalThis.DragEvent) => {
      if (!draggedKeyRef.current || !surfaceRef.current || !listRef.current) return;
      if (sourceIndexFor(draggedKeyRef.current) < 0) return;
      const bounds = surfaceRef.current.getBoundingClientRect();
      const inside = event.clientX >= bounds.left && event.clientX <= bounds.right
        && event.clientY >= bounds.top && event.clientY <= bounds.bottom;
      if (!inside) {
        if (activeSlotRef.current !== null) setActiveInsertion(null);
        return;
      }
      const insertionIndex = insertionAtPointer(event.clientY);
      if (insertionIndex !== null) setActiveInsertion(insertionIndex);
    };
    const trackExternalDropTarget = (event: globalThis.DragEvent) => {
      const surface = surfaceRef.current;
      const dataTransfer = event.dataTransfer;
      if (!surface || !dataTransfer) return;
      const source = dragData(dataTransfer) || draggedKeyRef.current;
      const sourceIsInThisList = sourceIndexFor(source) >= 0;
      const overThisSurface = surface.contains(event.target as Node | null);
      setExternalDropActive(
        overThisSurface && !sourceIsInThisList && isCalendarItemDrag(dataTransfer, source),
      );
    };
    document.addEventListener('drag', trackDragPointer, true);
    document.addEventListener('dragover', trackExternalDropTarget, true);
    document.addEventListener('dragend', clearDragState, true);
    document.addEventListener('drop', clearDragState, true);
    return () => {
      document.removeEventListener('drag', trackDragPointer, true);
      document.removeEventListener('dragover', trackExternalDropTarget, true);
      document.removeEventListener('dragend', clearDragState, true);
      document.removeEventListener('drop', clearDragState, true);
    };
  }, []);

  function finishDrag() {
    setLocalDraggedKey(null);
    setDragLayout(null);
    setExternalDropActive(false);
    props.onDraggedItemChange?.(null);
    setActiveInsertion(null);
    dragLayoutRef.current = null;
    draggedKeyRef.current = null;
    dragPointerOffsetRef.current = null;
  }

  function dropSlot(event: DragEvent, insertionIndex: number) {
    event.preventDefault();
    event.stopPropagation();
    const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKey;
    if (source) props.onReorder?.(source, insertionIndex);
    finishDrag();
  }

  return <div ref={surfaceRef}
    className={`today-drop-surface${props.className ? ` ${props.className}` : ''}`}
    aria-label={`${props.date} Todo 놓기`}
    data-external-drop-active={externalDropActive}
    onDragOver={(event) => {
      event.preventDefault();
      event.dataTransfer.dropEffect = 'move';
      const source = dragData(event.dataTransfer) || draggedKey;
      setExternalDropActive(
        !orderedKeysRef.current.includes(source ?? '')
        && isCalendarItemDrag(event.dataTransfer, source),
      );
    }}
    onDragLeave={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
        setExternalDropActive(false);
      }
    }}
    onDrop={(event) => {
      event.preventDefault();
      event.stopPropagation();
      const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKey;
      const sourceIsInThisList = source && ordered.some(
        (candidate) => calendarItemKey(candidate) === source,
      );
      const insertionIndex = sourceIsInThisList ? insertionAtPointer(event.clientY, source) : null;
      if (sourceIsInThisList && insertionIndex !== null) {
        props.onReorder?.(source, insertionIndex);
      } else if (source) {
        props.onDropItem?.(source);
      }
      finishDrag();
    }}>
    {externalDropActive && <div className="today-external-drop-overlay" aria-hidden="true">
      <span>여기에 놓기</span>
    </div>}
    {ordered.length === 0 ? <p className="empty-day">일정이 없습니다.</p> : <ul ref={listRef} className="today-list"
      data-dragging={Boolean(draggedKey)}
      style={dragLayout === null ? undefined : {
        '--drag-card-height': `${dragLayout.cardHeight}px`,
      } as React.CSSProperties}>
      {ordered.map((item, index) => {
        const itemKey = calendarItemKey(item);
        const deadline = deadlineLabel(item.endsAt, seoulDateKey(new Date().toISOString()), item.allDay);
        const courseName = visibleCourseName(item);
        return <Fragment key={itemKey}>
          <DropSlot insertionIndex={index} label={`${item.title} 일정 앞에 놓기`}
            draggedKey={draggedKey} reorderEnabled={reorderingWithinList} activeSlot={activeSlot}
            suppressed={activeSlot !== index}
            indicatorTop={indicatorTop}
            onActivate={setActiveInsertion} onDrop={dropSlot} />
          <li className={`today-item${item.completed ? ' is-completed' : ''}${draggedKey === itemKey ? ' is-drag-source' : ''}`}
            data-drag-source={draggedKey === itemKey}
            data-item-index={index}
            data-preview-shift={preview?.shifts[index] ?? 0}
            draggable aria-label={`${item.title} 일정`}
            style={{
              '--item-color': item.color,
              '--preview-shift': `${preview?.shifts[index] ?? 0}px`,
            } as React.CSSProperties}
            onContextMenu={(event) => {
              event.preventDefault();
              props.onContextMenu?.(item, event.clientX, event.clientY);
            }}
            onMouseDown={(event) => {
              const bounds = event.currentTarget.getBoundingClientRect();
              dragPointerOffsetRef.current = {
                x: Math.min(Math.max(event.clientX - bounds.left, 0), bounds.width),
                y: Math.min(Math.max(event.clientY - bounds.top, 0), bounds.height),
              };
            }}
            onDragStart={(event) => {
              useCardAsDragPreview(
                event,
                'today-list calendar-todo-preview',
                dragPointerOffsetRef.current,
              );
              draggedKeyRef.current = itemKey;
              measureDragLayout(index);
              event.dataTransfer.effectAllowed = 'move';
              event.dataTransfer.setData(CALENDAR_DRAG_TYPE, itemKey);
              setActiveInsertion(index + 1);
              setLocalDraggedKey(itemKey);
              props.onDraggedItemChange?.(itemKey);
            }}
            onDragEnd={finishDrag}>
            <label className="todo-complete-control">
              <input type="checkbox" checked={item.completed} aria-label={`${item.title} 완료`}
                onChange={() => props.onToggle(item)} />
              <span aria-hidden="true"><svg viewBox="0 0 16 16">
                <path d="M3.25 8.25 6.5 11.5 12.75 4.75" />
              </svg></span>
            </label>
            <button className="today-item-content" type="button" aria-label={`${item.title} 일정 열기`}
              onClick={() => props.onSelect(item)}>
              <span className="todo-card-leading">
                {courseName && <small className="course-name">{courseName}</small>}
                <OverflowTitle text={item.title} />
              </span>
              {(deadline || item.important) && <span
                className={`todo-card-meta${item.important && !deadline ? ' is-important-only' : ''}`}
                data-testid="todo-card-meta">
                {deadline && <small className="deadline-status">{deadline}</small>}
                {item.important && <ImportantBadge />}
              </span>}
            </button>
            <span className="drag-grip" aria-hidden="true">⠿</span>
          </li>
        </Fragment>;
      })}
      <DropSlot insertionIndex={ordered.length}
        label={`${ordered[ordered.length - 1].title} 일정 뒤에 놓기`}
        draggedKey={draggedKey} reorderEnabled={reorderingWithinList} activeSlot={activeSlot}
        suppressed={activeSlot !== ordered.length}
        indicatorTop={indicatorTop}
        onActivate={setActiveInsertion} onDrop={dropSlot} />
    </ul>}
  </div>;
}

interface DropSlotProps {
  insertionIndex: number;
  label: string;
  draggedKey: string | null;
  reorderEnabled: boolean;
  activeSlot: number | null;
  suppressed: boolean;
  indicatorTop: number;
  onActivate(insertionIndex: number): void;
  onDrop(event: DragEvent, insertionIndex: number): void;
}

function DropSlot({
  insertionIndex, label, draggedKey, reorderEnabled, activeSlot, suppressed, indicatorTop, onActivate, onDrop,
}: DropSlotProps) {
  const active = reorderEnabled && activeSlot === insertionIndex;
  return <li className={`today-drop-slot${active ? ' is-drop-gap' : ''}`}
    data-visible={Boolean(draggedKey && reorderEnabled)} data-active={active} data-gap-open={active}
    data-suppressed={suppressed}
    style={active ? {
      '--drop-indicator-top': `${indicatorTop}px`,
    } as React.CSSProperties : undefined}
    aria-label={label}
    onDragEnter={(event) => {
      if (!reorderEnabled) return;
      event.preventDefault();
      const source = draggedKey || event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
      if (source) onActivate(insertionIndex);
    }}
    onDragOver={(event) => {
      if (!reorderEnabled) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = 'move';
    }}
    onDrop={(event) => { if (reorderEnabled) onDrop(event, insertionIndex); }}>
    {active && <span>여기에 놓기</span>}
  </li>;
}

export function ImportantBadge() {
  return <span className="important-badge" aria-label="중요 일정">중요</span>;
}

function dragData(dataTransfer: DataTransfer) {
  return typeof dataTransfer.getData === 'function'
    ? dataTransfer.getData(CALENDAR_DRAG_TYPE)
    : '';
}

function isCalendarItemDrag(dataTransfer: DataTransfer, source?: string | null) {
  return Boolean(source)
    || Array.from(dataTransfer.types ?? []).includes(CALENDAR_DRAG_TYPE);
}
