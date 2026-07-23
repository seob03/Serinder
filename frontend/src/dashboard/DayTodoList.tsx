import { Fragment, useEffect, useLayoutEffect, useRef, useState, type DragEvent } from 'react';
import type { CalendarItem } from '../api/calendar';
import {
  CALENDAR_DRAG_TYPE, calendarItemKey, formatItemTimeRange, sortItemsForDate,
  type DropPlacement,
} from '../todos/todoScheduling';
import { seoulDateKey } from './CalendarBoard';
import { deadlineLabel } from './deadline';

export interface DayTodoListProps {
  date: string;
  items: CalendarItem[];
  onToggle(item: CalendarItem): void;
  onSelect(item: CalendarItem): void;
  onDropItem?(itemKey: string): void;
  onReorder?(draggedKey: string, targetKey: string, placement: DropPlacement): void;
  draggedItemKey?: string | null;
  onDraggedItemChange?(itemKey: string | null): void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
  marqueeTitles?: boolean;
  className?: string;
}

export function DayTodoList(props: DayTodoListProps) {
  const [localDraggedKey, setLocalDraggedKey] = useState<string | null>(null);
  const draggedKey = props.draggedItemKey === undefined ? localDraggedKey : props.draggedItemKey;
  const [activeSlot, setActiveSlot] = useState<string | null>(null);
  const activeCardPlacement = useRef<DropPlacement>('before');
  const ordered = sortItemsForDate(props.items, props.date);

  useEffect(() => {
    if (props.draggedItemKey === null) setActiveSlot(null);
  }, [props.draggedItemKey]);

  useEffect(() => {
    const clearSlot = () => setActiveSlot(null);
    document.addEventListener('dragend', clearSlot);
    document.addEventListener('drop', clearSlot);
    return () => {
      document.removeEventListener('dragend', clearSlot);
      document.removeEventListener('drop', clearSlot);
    };
  }, []);

  function finishDrag() {
    setLocalDraggedKey(null);
    props.onDraggedItemChange?.(null);
    setActiveSlot(null);
  }

  function dropSlot(event: DragEvent, targetKey: string, placement: DropPlacement) {
    event.preventDefault();
    event.stopPropagation();
    const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKey;
    if (source && source !== targetKey) props.onReorder?.(source, targetKey, placement);
    finishDrag();
  }

  function cardDropPlacement(event: DragEvent<HTMLElement>): DropPlacement {
    const bounds = event.currentTarget.getBoundingClientRect();
    return event.clientY < bounds.top + bounds.height / 2 ? 'before' : 'after';
  }

  function activateCardSlot(event: DragEvent<HTMLElement>, targetKey: string, nextKey?: string) {
    const source = draggedKey || event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
    if (!source) return;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = 'move';
    if (source === targetKey) return;
    const placement = cardDropPlacement(event);
    activeCardPlacement.current = placement;
    setActiveSlot(placement === 'after' && nextKey ? `before:${nextKey}` : `${placement}:${targetKey}`);
  }

  return <div className={`today-drop-surface${props.className ? ` ${props.className}` : ''}`}
    aria-label={`${props.date} Todo 놓기`}
    onDragOver={(event) => event.preventDefault()}
    onDrop={(event) => {
      event.preventDefault();
      const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKey;
      if (source) props.onDropItem?.(source);
      finishDrag();
    }}>
    {ordered.length === 0 ? <p className="empty-day">일정이 없습니다.</p> : <ul className="today-list">
      {ordered.map((item, index) => {
        const itemKey = calendarItemKey(item);
        const nextKey = ordered[index + 1] ? calendarItemKey(ordered[index + 1]) : undefined;
        const deadline = deadlineLabel(item.endsAt, seoulDateKey(new Date().toISOString()), item.allDay);
        return <Fragment key={itemKey}>
          <DropSlot targetKey={itemKey} placement="before" label={`${item.title} 일정 앞에 놓기`}
            draggedKey={draggedKey} activeSlot={activeSlot} onActivate={setActiveSlot} onDrop={dropSlot} />
          <li className="today-item" draggable aria-label={`${item.title} 일정`}
            style={{ '--item-color': item.color } as React.CSSProperties}
            onContextMenu={(event) => {
              event.preventDefault();
              props.onContextMenu?.(item, event.clientX, event.clientY);
            }}
            onDragStart={(event) => {
              event.dataTransfer.effectAllowed = 'move';
              event.dataTransfer.setData(CALENDAR_DRAG_TYPE, itemKey);
              setLocalDraggedKey(itemKey);
              props.onDraggedItemChange?.(itemKey);
            }}
            onDragEnd={finishDrag}
            onDragOver={(event) => activateCardSlot(event, itemKey, nextKey)}
            onDrop={(event) => {
              const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKey;
              if (!source) return;
              if (draggedKey) {
                dropSlot(event, itemKey, activeCardPlacement.current);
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
              {props.marqueeTitles
                ? <OverflowMarquee text={`${item.important ? '★ ' : ''}${item.title} · ${
                  item.type === 'PERSONAL_TODO' ? '할 일' : item.courseName}`} />
                : <span>{item.important && <span aria-label="중요">★ </span>}{item.title} · {
                  item.type === 'PERSONAL_TODO' ? '할 일' : item.courseName}</span>}
              <small>{formatItemTimeRange(item)}</small>
              {deadline && <small className="deadline-status">{deadline}</small>}
            </button>
            <span className="drag-grip" aria-hidden="true">⠿</span>
          </li>
        </Fragment>;
      })}
      <DropSlot targetKey={calendarItemKey(ordered[ordered.length - 1])} placement="after"
        label={`${ordered[ordered.length - 1].title} 일정 뒤에 놓기`}
        draggedKey={draggedKey} activeSlot={activeSlot} onActivate={setActiveSlot} onDrop={dropSlot} />
    </ul>}
  </div>;
}

interface DropSlotProps {
  targetKey: string;
  placement: DropPlacement;
  label: string;
  draggedKey: string | null;
  activeSlot: string | null;
  onActivate(slotKey: string): void;
  onDrop(event: DragEvent, targetKey: string, placement: DropPlacement): void;
}

function DropSlot({ targetKey, placement, label, draggedKey, activeSlot, onActivate, onDrop }: DropSlotProps) {
  const slotKey = `${placement}:${targetKey}`;
  const active = activeSlot === slotKey;
  return <li className="today-drop-slot" data-visible={Boolean(draggedKey)} data-active={active}
    aria-label={label}
    onDragEnter={(event) => {
      event.preventDefault();
      const source = draggedKey || event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
      if (source && source !== targetKey) onActivate(slotKey);
    }}
    onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }}
    onDrop={(event) => onDrop(event, targetKey, placement)}>
    {active && <span>여기에 놓기</span>}
  </li>;
}

function OverflowMarquee({ text }: { text: string }) {
  const measureRef = useRef<HTMLSpanElement>(null);
  const [overflowDistance, setOverflowDistance] = useState(0);

  useLayoutEffect(() => {
    const element = measureRef.current;
    if (!element) return;
    const update = () => setOverflowDistance(Math.max(0, element.scrollWidth - element.clientWidth));
    update();
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(update);
    observer?.observe(element);
    window.addEventListener('resize', update);
    return () => {
      observer?.disconnect();
      window.removeEventListener('resize', update);
    };
  }, [text]);

  const overflowing = overflowDistance > 1;
  const duration = Math.min(8, Math.max(2.5, overflowDistance / 55));
  return <span className="todo-title-marquee" data-overflow={overflowing} title={text}
    style={{
      '--marquee-distance': `${overflowDistance}px`,
      '--marquee-duration': `${duration}s`,
    } as React.CSSProperties}>
    <span ref={measureRef} className="todo-title-measure">{text}</span>
    {overflowing && <span className="todo-title-track" aria-hidden="true">
      <span>{text}</span>
    </span>}
  </span>;
}
