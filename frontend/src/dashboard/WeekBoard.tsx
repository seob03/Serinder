import { useEffect, useState, type DragEvent } from 'react';
import type { CalendarItem } from '../api/calendar';
import { addDaysToDateKey, itemsForDate } from './CalendarBoard';
import { CALENDAR_DRAG_TYPE, type DropPlacement } from '../todos/todoScheduling';
import { DayTodoList } from './DayTodoList';

interface WeekBoardProps {
  weekStart: string;
  items: CalendarItem[];
  selectedDate: string;
  onPrevious(): void;
  onNext(): void;
  onThisWeek(): void;
  onShowMonth(): void;
  onSelectDate(date: string): void;
  onSelectItem(item: CalendarItem, renderedDate: string): void;
  onToggle(item: CalendarItem): void;
  onCreate(date: string): void;
  onDropItem?(itemKey: string, date: string): void;
  onReorder?(draggedKey: string, targetKey: string, date: string, placement: DropPlacement): void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
}

const weekdays = ['일', '월', '화', '수', '목', '금', '토'];

export function WeekBoard(props: WeekBoardProps) {
  const [draggedItemKey, setDraggedItemKey] = useState<string | null>(null);
  const [todoDragging, setTodoDragging] = useState(false);
  const [hoveredDate, setHoveredDate] = useState<string | null>(null);
  const days = Array.from({ length: 7 }, (_, index) => addDaysToDateKey(props.weekStart, index));
  const weekEnd = days[6];

  useEffect(() => {
    const begin = (event: globalThis.DragEvent) => {
      const dataTransfer = event.dataTransfer;
      if (!dataTransfer) return;
      const itemKey = typeof dataTransfer.getData === 'function'
        ? dataTransfer.getData(CALENDAR_DRAG_TYPE) : '';
      if (itemKey || Array.from(dataTransfer.types ?? []).includes(CALENDAR_DRAG_TYPE)) {
        setTodoDragging(true);
      }
    };
    const clear = () => {
      setDraggedItemKey(null);
      setTodoDragging(false);
      setHoveredDate(null);
    };
    document.addEventListener('dragstart', begin);
    document.addEventListener('dragend', clear, true);
    document.addEventListener('drop', clear, true);
    return () => {
      document.removeEventListener('dragstart', begin);
      document.removeEventListener('dragend', clear, true);
      document.removeEventListener('drop', clear, true);
    };
  }, []);

  return <section className="calendar-board week-board" aria-label="주간 달력">
    <header className="calendar-toolbar">
      <div className="month-controls">
        <button type="button" aria-label="이전 주" onClick={props.onPrevious}>‹</button>
        <button type="button" aria-label="다음 주" onClick={props.onNext}>›</button>
        <button type="button" onClick={props.onThisWeek}>이번 주</button>
      </div>
      <h2>{weekLabel(props.weekStart, weekEnd)}</h2>
      <button className="calendar-view-toggle" type="button" onClick={props.onShowMonth}>월간 보기</button>
    </header>
    <div className="week-grid">
      {days.map((key, index) => {
        const [year, month, day] = key.split('-').map(Number);
        const dayItems = itemsForDate(props.items, key);
        const completed = dayItems.filter((item) => item.completed).length;
        return <article key={key} role="region" aria-label={`${year}년 ${month}월 ${day}일 할 일`}
          className={`week-day week-todo-column${key === props.selectedDate ? ' selected-day' : ''}${hoveredDate === key ? ' is-drop-hovered' : ''}`}
          data-drop-eligible={todoDragging} data-drop-hovered={hoveredDate === key}
          onDragEnter={(event) => {
            if (!todoDragging && !calendarDragKey(event)) return;
            event.preventDefault();
            setTodoDragging(true);
            setHoveredDate(key);
          }}
          onDragLeave={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null)
              && hoveredDate === key) setHoveredDate(null);
          }}
          onDragOver={(event) => {
            if (!todoDragging && !calendarDragKey(event)) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = 'move';
            setTodoDragging(true);
            setHoveredDate(key);
          }}>
          <header className="week-day-header">
            <span className="week-day-name">{weekdays[index]}</span>
            <div>
              <button className="day-number" type="button"
                aria-label={`${year}년 ${month}월 ${day}일 선택`}
                onClick={() => props.onSelectDate(key)}>{day}</button></div>
            <button className="week-add-todo" type="button" aria-label={`${year}년 ${month}월 ${day}일 새 할 일`}
              onClick={() => props.onCreate(key)}>＋</button>
          </header>
          <p className="week-progress-label">{completed} / {dayItems.length} 완료</p>
          <progress max={Math.max(dayItems.length, 1)} value={completed}>{completed} / {dayItems.length}</progress>
          <DayTodoList date={key} items={dayItems} onToggle={props.onToggle}
            draggedItemKey={draggedItemKey} onDraggedItemChange={(itemKey) => {
              setDraggedItemKey(itemKey);
              setTodoDragging(Boolean(itemKey));
            }}
            onContextMenu={props.onContextMenu}
            onSelect={(item) => props.onSelectItem(item, key)}
            onDropItem={(itemKey) => props.onDropItem?.(itemKey, key)}
            onReorder={(draggedKey, targetKey, placement) => props.onReorder?.(draggedKey, targetKey, key, placement)} />
        </article>;
      })}
    </div>
  </section>;
}

function calendarDragKey(event: DragEvent) {
  return event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
}

function weekLabel(start: string, end: string) {
  const [startYear, startMonth, startDay] = start.split('-').map(Number);
  const [endYear, endMonth, endDay] = end.split('-').map(Number);
  if (startYear !== endYear) {
    return `${startYear}년 ${startMonth}월 ${startDay}일 – ${endYear}년 ${endMonth}월 ${endDay}일`;
  }
  if (startMonth !== endMonth) {
    return `${startYear}년 ${startMonth}월 ${startDay}일 – ${endMonth}월 ${endDay}일`;
  }
  return `${startYear}년 ${startMonth}월 ${startDay}일 – ${endDay}일`;
}
