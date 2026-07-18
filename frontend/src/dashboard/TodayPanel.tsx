import { useState } from 'react';
import type { CalendarItem } from '../api/calendar';
import { CALENDAR_DRAG_TYPE, calendarItemKey, formatItemTimeRange, sortItemsForDate } from '../todos/todoScheduling';

interface TodayPanelProps {
  date: string;
  items: CalendarItem[];
  error: string;
  onToggle(item: CalendarItem): void;
  onSelect(item: CalendarItem): void;
  onCreate(): void;
  onDropItem?(itemKey: string): void;
  onReorder?(draggedKey: string, targetKey: string): void;
}

export function TodayPanel(props: TodayPanelProps) {
  const [announcement, setAnnouncement] = useState('');
  const [, month, day] = props.date.split('-').map(Number);
  const completed = props.items.filter((item) => item.completed).length;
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
      }}>
    {props.items.length === 0 ? <p className="empty-day">이 날짜에는 일정이 없습니다.</p> : <ul className="today-list">
      {sortItemsForDate(props.items, props.date)
        .map((item, index, ordered) => <li key={`${item.type}-${item.id}`} draggable aria-label={`${item.title} 순서 이동`}
        style={{ '--item-color': item.color } as React.CSSProperties}
        onDragStart={(event) => {
          event.dataTransfer.effectAllowed = 'move';
          event.dataTransfer.setData(CALENDAR_DRAG_TYPE, calendarItemKey(item));
        }}
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          event.stopPropagation();
          props.onReorder?.(event.dataTransfer.getData(CALENDAR_DRAG_TYPE), calendarItemKey(item));
        }}>
        <input type="checkbox" checked={item.completed} aria-label={`${item.title} 완료`}
          onChange={() => props.onToggle(item)} />
        <button type="button" onClick={() => props.onSelect(item)}>
          <span>{item.important && <span aria-label="중요">★ </span>}{item.title} · {item.type === 'PERSONAL_TODO' ? '할 일' : item.courseName}</span>
          <small>{formatItemTimeRange(item)}</small>
        </button>
        {index > 0 && <button type="button" aria-label={`${item.title} 위로 이동`}
          onClick={() => { props.onReorder?.(calendarItemKey(item), calendarItemKey(ordered[index - 1])); setAnnouncement(`${item.title} 일정을 위로 이동했습니다.`); }}>↑</button>}
        {index < ordered.length - 1 && <button type="button" aria-label={`${item.title} 아래로 이동`}
          onClick={() => { props.onReorder?.(calendarItemKey(item), calendarItemKey(ordered[index + 1])); setAnnouncement(`${item.title} 일정을 아래로 이동했습니다.`); }}>↓</button>}
      </li>)}
    </ul>}
    <p className="visually-hidden" role="status" aria-live="polite">{announcement}</p>
    </div>
  </aside>;
}
