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
  const [draggedCardHeight, setDraggedCardHeight] = useState<number | null>(null);
  const [activeSlot, setActiveSlot] = useState<number | null>(null);
  const activeSlotRef = useRef<number | null>(null);
  const onDraggedItemChangeRef = useRef(props.onDraggedItemChange);
  const ordered = sortItemsForDate(props.items, props.date);
  const draggedIndex = draggedKey
    ? ordered.findIndex((item) => calendarItemKey(item) === draggedKey)
    : -1;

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
      setDraggedCardHeight(null);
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
    setDraggedCardHeight(null);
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
    const placement = cardDropPlacement(event);
    setActiveInsertion(targetIndex + (placement === 'after' ? 1 : 0));
  }

  function activateNearestSlot(event: DragEvent<HTMLDivElement>) {
    const source = draggedKey || event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
    if (!source) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';

    const cards = Array.from(
      event.currentTarget.querySelectorAll<HTMLElement>('.today-item:not([data-drag-source="true"])'),
    );
    const nextCard = cards.find((card) => {
      const bounds = card.getBoundingClientRect();
      return event.clientY < bounds.top + bounds.height / 2;
    });
    setActiveInsertion(nextCard ? Number(nextCard.dataset.itemIndex) : ordered.length);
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
    {ordered.length === 0 ? <p className="empty-day">일정이 없습니다.</p> : <ul className="today-list"
      data-dragging={Boolean(draggedKey)}
      style={draggedCardHeight === null ? undefined : {
        '--drag-card-height': `${draggedCardHeight}px`,
      } as React.CSSProperties}>
      {ordered.map((item, index) => {
        const itemKey = calendarItemKey(item);
        const deadline = deadlineLabel(item.endsAt, seoulDateKey(new Date().toISOString()), item.allDay);
        const subject = item.courseName ?? (item.type === 'PERSONAL_TODO' ? DEFAULT_TODO_SUBJECT : null);
        return <Fragment key={itemKey}>
          <DropSlot insertionIndex={index} label={`${item.title} 일정 앞에 놓기`}
            draggedKey={draggedKey} activeSlot={activeSlot}
            suppressed={draggedIndex === index}
            onActivate={setActiveInsertion} onDrop={dropSlot} />
          <li className={`today-item${draggedKey === itemKey ? ' is-drag-source' : ''}`}
            data-drag-source={draggedKey === itemKey}
            data-item-index={index}
            draggable aria-label={`${item.title} 일정`}
            style={{ '--item-color': item.color } as React.CSSProperties}
            onContextMenu={(event) => {
              event.preventDefault();
              props.onContextMenu?.(item, event.clientX, event.clientY);
            }}
            onDragStart={(event) => {
              useCardAsDragPreview(event, 'today-list');
              const cardHeight = event.currentTarget.getBoundingClientRect().height;
              setDraggedCardHeight(cardHeight);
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
        draggedKey={draggedKey} activeSlot={activeSlot} suppressed={false}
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
  onActivate(insertionIndex: number): void;
  onDrop(event: DragEvent, insertionIndex: number): void;
}

function DropSlot({
  insertionIndex, label, draggedKey, activeSlot, suppressed, onActivate, onDrop,
}: DropSlotProps) {
  const active = activeSlot === insertionIndex;
  return <li className={`today-drop-slot${active ? ' is-drop-gap' : ''}`}
    data-visible={Boolean(draggedKey)} data-active={active} data-gap-open={active}
    data-suppressed={suppressed}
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
