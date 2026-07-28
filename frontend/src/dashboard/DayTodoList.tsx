import { Fragment, useEffect, useRef, useState, type DragEvent } from 'react';
import type { CalendarItem } from '../api/calendar';
import {
  CALENDAR_DRAG_TYPE, calendarItemKey, sortItemsForDate,
  type DropPlacement,
} from '../todos/todoScheduling';
import { seoulDateKey } from './CalendarBoard';
import { deadlineLabel } from './deadline';
import { useCardAsDragPreview } from './dragPreview';
import { OverflowTitle } from './OverflowTitle';
import { DEFAULT_TODO_SUBJECT } from '../todos/TodoEditor';
import { createTodoTransformPreview } from './todoTransformPreview';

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
  const listRef = useRef<HTMLUListElement>(null);
  const [dragLayout, setDragLayout] = useState<{
    cardHeight: number;
    cardDistance: number;
    cardTops: number[];
    cardHeights: number[];
    listTop: number;
  } | null>(null);
  const [activeSlot, setActiveSlot] = useState<number | null>(null);
  const activeSlotRef = useRef<number | null>(null);
  const onDraggedItemChangeRef = useRef(props.onDraggedItemChange);
  const ordered = sortItemsForDate(props.items, props.date);
  const draggedIndex = draggedKey
    ? ordered.findIndex((item) => calendarItemKey(item) === draggedKey)
    : -1;
  const preview = dragLayout && draggedIndex >= 0 && activeSlot !== null
    ? createTodoTransformPreview(
      ordered.length, draggedIndex, activeSlot, dragLayout.cardDistance,
    )
    : null;
  const indicatorTop = preview
    ? dragLayout?.cardTops[preview.destinationIndex] ?? 0
    : dragLayout && activeSlot !== null
      ? activeSlot < dragLayout.cardTops.length
        ? dragLayout.cardTops[activeSlot]
        : (dragLayout.cardTops.at(-1) ?? 0) + dragLayout.cardDistance
      : 0;

  function measureDragLayout() {
    const list = listRef.current;
    const cards = Array.from(list?.querySelectorAll<HTMLElement>('.today-item') ?? []);
    const bounds = cards.map((card) => card.getBoundingClientRect());
    const listTop = list?.getBoundingClientRect().top ?? 0;
    const fallbackHeight = bounds.find((bound) => bound.height > 0)?.height ?? 68;
    const measuredDistance = bounds.length > 1
      ? bounds.slice(1).map((bound, cardIndex) => bound.top - bounds[cardIndex].top)
        .find((distance) => distance > 0)
      : undefined;
    const cardDistance = measuredDistance ?? fallbackHeight + 3;
    const layout = {
      cardHeight: fallbackHeight,
      cardDistance,
      cardTops: bounds.map((bound) => bound.top - listTop),
      cardHeights: bounds.map((bound) => bound.height || fallbackHeight),
      listTop,
    };
    setDragLayout(layout);
    return layout;
  }

  function setActiveInsertion(insertionIndex: number | null) {
    const normalized = insertionIndex !== null
      && draggedIndex >= 0
      && (insertionIndex === draggedIndex || insertionIndex === draggedIndex + 1)
      ? draggedIndex + 1
      : insertionIndex;
    activeSlotRef.current = normalized;
    setActiveSlot(normalized);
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
      onDraggedItemChangeRef.current?.(null);
      setActiveSlot(null);
      queueMicrotask(() => {
        activeSlotRef.current = null;
      });
    };
    document.addEventListener('dragend', clearDragState, true);
    document.addEventListener('drop', clearDragState, true);
    return () => {
      document.removeEventListener('dragend', clearDragState, true);
      document.removeEventListener('drop', clearDragState, true);
    };
  }, []);

  function finishDrag() {
    setLocalDraggedKey(null);
    setDragLayout(null);
    props.onDraggedItemChange?.(null);
    setActiveInsertion(null);
  }

  function dropSlot(event: DragEvent, insertionIndex: number) {
    event.preventDefault();
    event.stopPropagation();
    const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKey;
    if (source) props.onReorder?.(source, insertionIndex);
    finishDrag();
  }

  function cardDropPlacement(event: DragEvent<HTMLElement>): DropPlacement {
    const bounds = event.currentTarget.getBoundingClientRect();
    return event.clientY < bounds.top + bounds.height / 2 ? 'before' : 'after';
  }

  function activateCardSlot(event: DragEvent<HTMLElement>, targetIndex: number) {
    const source = draggedKey || event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
    if (!source) return;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = 'move';
    const layout = dragLayout ?? measureDragLayout();
    const midpoint = layout.listTop
      + (layout.cardTops[targetIndex] ?? targetIndex * layout.cardDistance)
      + (layout.cardHeights[targetIndex] ?? layout.cardHeight) / 2;
    const placement: DropPlacement = event.clientY < midpoint ? 'before' : 'after';
    setActiveInsertion(targetIndex + (placement === 'after' ? 1 : 0));
  }

  function activateNearestSlot(event: DragEvent<HTMLDivElement>) {
    const source = draggedKey || event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
    if (!source) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';

    const layout = dragLayout ?? measureDragLayout();
    const nextIndex = ordered.findIndex((_, index) => (
      event.clientY < layout.listTop
        + (layout.cardTops[index] ?? index * layout.cardDistance)
        + (layout.cardHeights[index] ?? layout.cardHeight) / 2
    ));
    setActiveInsertion(nextIndex >= 0 ? nextIndex : ordered.length);
  }

  return <div className={`today-drop-surface${props.className ? ` ${props.className}` : ''}`}
    aria-label={`${props.date} Todo 놓기`}
    onDragOverCapture={activateNearestSlot}
    onDragOver={(event) => event.preventDefault()}
    onDrop={(event) => {
      event.preventDefault();
      const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKey;
      const sourceIsInThisList = source && ordered.some(
        (candidate) => calendarItemKey(candidate) === source,
      );
      if (sourceIsInThisList && activeSlotRef.current !== null) {
        props.onReorder?.(source, activeSlotRef.current);
      } else if (source) {
        props.onDropItem?.(source);
      }
      finishDrag();
    }}>
    {ordered.length === 0 ? <p className="empty-day">일정이 없습니다.</p> : <ul ref={listRef} className="today-list"
      data-dragging={Boolean(draggedKey)}
      style={dragLayout === null ? undefined : {
        '--drag-card-height': `${dragLayout.cardHeight}px`,
      } as React.CSSProperties}>
      {ordered.map((item, index) => {
        const itemKey = calendarItemKey(item);
        const deadline = deadlineLabel(item.endsAt, seoulDateKey(new Date().toISOString()), item.allDay);
        const subject = item.courseName ?? (item.type === 'PERSONAL_TODO' ? DEFAULT_TODO_SUBJECT : null);
        return <Fragment key={itemKey}>
          <DropSlot insertionIndex={index} label={`${item.title} 일정 앞에 놓기`}
            draggedKey={draggedKey} activeSlot={activeSlot}
            suppressed={activeSlot !== index}
            indicatorTop={indicatorTop}
            onActivate={setActiveInsertion} onDrop={dropSlot} />
          <li className={`today-item${draggedKey === itemKey ? ' is-drag-source' : ''}`}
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
            onDragStart={(event) => {
              useCardAsDragPreview(event, 'today-list');
              const cardHeight = event.currentTarget.getBoundingClientRect().height || 68;
              const layout = measureDragLayout();
              if (layout.cardHeight !== cardHeight) {
                setDragLayout({ ...layout, cardHeight });
              }
              event.dataTransfer.effectAllowed = 'move';
              event.dataTransfer.setData(CALENDAR_DRAG_TYPE, itemKey);
              setActiveInsertion(index + 1);
              setLocalDraggedKey(itemKey);
              props.onDraggedItemChange?.(itemKey);
            }}
            onDragEnd={finishDrag}
            onDragOver={(event) => activateCardSlot(event, index)}
            onDrop={(event) => {
              const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKey;
              if (!source) return;
              const sourceIsInThisList = ordered.some(
                (candidate) => calendarItemKey(candidate) === source,
              );
              if (sourceIsInThisList) {
                const fallbackInsertion = index
                  + (cardDropPlacement(event) === 'after' ? 1 : 0);
                dropSlot(event, activeSlotRef.current ?? fallbackInsertion);
              } else {
                event.preventDefault();
                event.stopPropagation();
                props.onDropItem?.(source);
                finishDrag();
              }
            }}>
            <input type="checkbox" checked={item.completed} aria-label={`${item.title} 완료`}
              onChange={() => props.onToggle(item)} />
            <button className="today-item-content" type="button" aria-label={`${item.title} 일정 열기`}
              onClick={() => props.onSelect(item)}>
              <OverflowTitle text={item.title} />
              {subject && <OverflowTitle text={subject} className="course-name" />}
              {deadline && <span className="todo-card-meta" data-testid="todo-card-meta">
                {deadline && <small className="deadline-status">{deadline}</small>}
              </span>}
            </button>
            {item.important && <ImportantBadge />}
            <span className="drag-grip" aria-hidden="true">⠿</span>
          </li>
        </Fragment>;
      })}
      <DropSlot insertionIndex={ordered.length}
        label={`${ordered[ordered.length - 1].title} 일정 뒤에 놓기`}
        draggedKey={draggedKey} activeSlot={activeSlot}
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
  activeSlot: number | null;
  suppressed: boolean;
  indicatorTop: number;
  onActivate(insertionIndex: number): void;
  onDrop(event: DragEvent, insertionIndex: number): void;
}

function DropSlot({
  insertionIndex, label, draggedKey, activeSlot, suppressed, indicatorTop, onActivate, onDrop,
}: DropSlotProps) {
  const active = activeSlot === insertionIndex;
  return <li className={`today-drop-slot${active ? ' is-drop-gap' : ''}`}
    data-visible={Boolean(draggedKey)} data-active={active} data-gap-open={active}
    data-suppressed={suppressed}
    style={active ? {
      '--drop-indicator-top': `${indicatorTop}px`,
    } as React.CSSProperties : undefined}
    aria-label={label}
    onDragEnter={(event) => {
      event.preventDefault();
      const source = draggedKey || event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
      if (source) onActivate(insertionIndex);
    }}
    onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }}
    onDrop={(event) => onDrop(event, insertionIndex)}>
    {active && <span>여기에 놓기</span>}
  </li>;
}

export function ImportantBadge() {
  return <span className="important-badge" aria-label="중요 일정">
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="m12 3 2.7 5.5 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z" />
    </svg>
  </span>;
}
