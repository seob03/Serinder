import type { CalendarItem } from '../api/calendar';
import type { DropPlacement } from '../todos/todoScheduling';
import { DayTodoList } from './DayTodoList';

interface TodayPanelProps {
  date: string;
  items: CalendarItem[];
  error: string;
  onToggle(item: CalendarItem): void;
  onSelect(item: CalendarItem): void;
  onCreate(): void;
  onDropItem?(itemKey: string): void;
  onReorder?(draggedKey: string, targetKey: string, placement: DropPlacement): void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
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
    <DayTodoList date={props.date} items={props.items} onToggle={props.onToggle} onSelect={props.onSelect}
      onDropItem={props.onDropItem} onReorder={props.onReorder} onContextMenu={props.onContextMenu}
      marqueeTitles />
  </aside>;
}
