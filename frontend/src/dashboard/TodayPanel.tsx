import type { CalendarItem } from '../api/calendar';
import { CALENDAR_DRAG_TYPE, calendarItemKey } from '../todos/todoScheduling';

interface TodayPanelProps {
  date: string;
  items: CalendarItem[];
  error: string;
  onToggle(item: CalendarItem): void;
  onSelect(item: CalendarItem): void;
  onCreate(): void;
  onReorder?(draggedKey: string, targetKey: string): void;
}

export function TodayPanel(props: TodayPanelProps) {
  const [, month, day] = props.date.split('-').map(Number);
  const completed = props.items.filter((item) => item.completed).length;
  return <aside className="today-panel" aria-label="선택 날짜 패널">
    <header><div><p className="eyebrow">SELECTED DAY</p><h2>{month}월 {day}일 일정</h2></div>
      <button type="button" onClick={props.onCreate}>새 할 일</button></header>
    <p className="progress-label">{completed} / {props.items.length} 완료</p>
    <progress max={Math.max(props.items.length, 1)} value={completed}>{completed} / {props.items.length}</progress>
    {props.error && <p className="form-error" role="alert">{props.error}</p>}
    {props.items.length === 0 ? <p className="empty-day">이 날짜에는 일정이 없습니다.</p> : <ul className="today-list">
      {[...props.items].sort((left, right) => left.displayOrder - right.displayOrder || left.startsAt.localeCompare(right.startsAt))
        .map((item) => <li key={`${item.type}-${item.id}`} draggable aria-label={`${item.title} 순서 이동`}
        style={{ '--item-color': item.color } as React.CSSProperties}
        onDragStart={(event) => {
          event.dataTransfer.effectAllowed = 'move';
          event.dataTransfer.setData(CALENDAR_DRAG_TYPE, calendarItemKey(item));
        }}
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          props.onReorder?.(event.dataTransfer.getData(CALENDAR_DRAG_TYPE), calendarItemKey(item));
        }}>
        <input type="checkbox" checked={item.completed} aria-label={`${item.title} 완료`}
          onChange={() => props.onToggle(item)} />
        <button type="button" onClick={() => props.onSelect(item)}>
          <span>{item.important && <span aria-label="중요">★ </span>}{item.title} · {item.type === 'PERSONAL_TODO' ? '할 일' : item.courseName}</span>
          <small>{formatTime(item)}</small>
        </button>
      </li>)}
    </ul>}
  </aside>;
}

function formatTime(item: CalendarItem) {
  if (item.allDay) return '하루 종일';
  return new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit' }).format(new Date(item.startsAt));
}
