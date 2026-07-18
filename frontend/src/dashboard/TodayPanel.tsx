import { Fragment, useRef, useState, type DragEvent } from 'react';
import type { CalendarItem } from '../api/calendar';
import {
  CALENDAR_DRAG_TYPE, calendarItemKey, formatItemTimeRange, sortItemsForDate,
  type DropPlacement,
} from '../todos/todoScheduling';

interface TodayPanelProps {
  date: string;
  items: CalendarItem[];
  error: string;
  onToggle(item: CalendarItem): void;
  onSelect(item: CalendarItem): void;
  onCreate(): void;
  onDropItem?(itemKey: string): void;
  onReorder?(draggedKey: string, targetKey: string, placement: DropPlacement): void;
}

export function TodayPanel(props: TodayPanelProps) {
  const [draggedKey, setDraggedKey] = useState<string | null>(null);
  const [activeSlot, setActiveSlot] = useState<string | null>(null);
  const activeCardPlacement = useRef<DropPlacement>('before');
  const [, month, day] = props.date.split('-').map(Number);
  const completed = props.items.filter((item) => item.completed).length;
  const ordered = sortItemsForDate(props.items, props.date);

  function finishDrag() {
    setDraggedKey(null);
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
    if (!draggedKey) return;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = 'move';
    if (draggedKey === targetKey) return;
    const placement = cardDropPlacement(event);
    activeCardPlacement.current = placement;
    setActiveSlot(placement === 'after' && nextKey ? `before:${nextKey}` : `${placement}:${targetKey}`);
  }

  return <aside className="today-panel" aria-label="선택 날짜 패널">
    <header><div><p className="eyebrow">SELECTED DAY</p><h2>{month}월 {day}일 일정</h2></div>
      <button type="button" onClick={props.onCreate}>새 할 일</button></header>
    <p className="progress-label">{completed} / {props.items.length} 완료</p>
    <progress max={Math.max(props.items.length, 1)} value={completed}>{completed} / {props.items.length}</progress>
    {props.error && <p className="form-error" role="alert">{props.error}</p>}
    <div className="today-drop-surface" aria-label={`${props.date} Todo 놓기`}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        event.preventDefault();
        props.onDropItem?.(event.dataTransfer.getData(CALENDAR_DRAG_TYPE));
        finishDrag();
      }}>
      {ordered.length === 0 ? <p className="empty-day">이 날짜에는 일정이 없습니다.</p> : <ul className="today-list">
        {ordered.map((item, index) => {
          const itemKey = calendarItemKey(item);
          const nextKey = ordered[index + 1] ? calendarItemKey(ordered[index + 1]) : undefined;
          return <Fragment key={itemKey}>
            <DropSlot targetKey={itemKey} placement="before" label={`${item.title} 일정 앞에 놓기`}
              draggedKey={draggedKey} activeSlot={activeSlot} onActivate={setActiveSlot} onDrop={dropSlot} />
            <li className="today-item" data-dragging={draggedKey === itemKey}
              style={{ '--item-color': item.color } as React.CSSProperties}
              onDragOver={(event) => activateCardSlot(event, itemKey, nextKey)}
              onDrop={(event) => {
                if (draggedKey) dropSlot(event, itemKey, activeCardPlacement.current);
              }}>
              <input type="checkbox" checked={item.completed} aria-label={`${item.title} 완료`}
                onChange={() => props.onToggle(item)} />
              <button className="today-item-content" type="button" onClick={() => props.onSelect(item)}>
                <span>{item.important && <span aria-label="중요">★ </span>}{item.title} · {item.type === 'PERSONAL_TODO' ? '할 일' : item.courseName}</span>
                <small>{formatItemTimeRange(item)}</small>
              </button>
              <button className="drag-grip" type="button" draggable aria-label={`${item.title} 일정 이동`}
                onDragStart={(event) => {
                  event.dataTransfer.effectAllowed = 'move';
                  event.dataTransfer.setData(CALENDAR_DRAG_TYPE, itemKey);
                  setDraggedKey(itemKey);
                }}
                onDragEnd={finishDrag}>
                <span aria-hidden="true">⠿</span>
              </button>
            </li>
          </Fragment>;
        })}
        <DropSlot targetKey={calendarItemKey(ordered[ordered.length - 1])} placement="after"
          label={`${ordered[ordered.length - 1].title} 일정 뒤에 놓기`}
          draggedKey={draggedKey} activeSlot={activeSlot} onActivate={setActiveSlot} onDrop={dropSlot} />
      </ul>}
    </div>
  </aside>;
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
