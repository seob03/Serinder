import { useEffect, useState, type DragEvent } from 'react';
import type { CalendarItem } from '../api/calendar';
import { addDaysToDateKey, itemsForDate, seoulDateKey } from './calendarDates';
import { CALENDAR_DRAG_TYPE } from '../todos/todoScheduling';
import { DayTodoList } from './DayTodoList';

interface WeekBoardProps {
  weekStart: string;
  items: CalendarItem[];
  selectedDate: string | null;
  scrollRequest?: AgendaScrollRequest;
  onPrevious?(): void;
  onNext?(): void;
  onThisWeek?(): void;
  onShowMonth?(): void;
  onSelectDate(date: string): void;
  onSelectItem(item: CalendarItem, renderedDate: string): void;
  onToggle(item: CalendarItem): void;
  onCreate(date: string): void;
  onDropItem?(itemKey: string, date: string): void;
  onReorder?(draggedKey: string, date: string, insertionIndex: number): void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
}

export interface AgendaScrollRequest {
  date: string;
  requestId: number;
  focus: boolean;
}

const weekdays = ['일', '월', '화', '수', '목', '금', '토'];

export function WeekBoard(props: WeekBoardProps) {
  const [draggedItemKey, setDraggedItemKey] = useState<string | null>(null);
  const [todoDragging, setTodoDragging] = useState(false);
  const [hoveredDate, setHoveredDate] = useState<string | null>(null);
  const days = Array.from({ length: 7 }, (_, index) => addDaysToDateKey(props.weekStart, index));
  const today = seoulDateKey(new Date().toISOString());
  const dayGroups = days.map((date) => ({ date, items: itemsForDate(props.items, date) }));
  const weekItems = dayGroups.flatMap((group) => group.items);
  const completedCount = weekItems.filter((item) => item.completed).length;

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

  useEffect(() => {
    if (!props.scrollRequest) return;
    const target = document.getElementById(`agenda-${props.scrollRequest.date}`);
    if (!target) return;
    const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
    target.scrollIntoView?.({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' });
    if (props.scrollRequest.focus) {
      target.querySelector<HTMLElement>('.day-number')?.focus({ preventScroll: true });
    }
  }, [props.scrollRequest?.requestId, props.scrollRequest?.date, props.scrollRequest?.focus]);

  return <section className="week-board week-agenda" aria-label="주간 달력">
    <div className="week-overview">
      <p>이번 주 <strong>{weekItems.length}개</strong>의 할 일 <span>· {completedCount}개 완료</span></p>
      {weekItems.length > 0 && <progress aria-label="이번 주 완료율" max={weekItems.length} value={completedCount} />}
    </div>
    <nav className="week-date-strip" aria-label="이번 주 날짜">
      {dayGroups.map(({ date, items }, index) => <button key={date} type="button" aria-pressed={date === props.selectedDate}
        aria-current={date === props.selectedDate ? 'date' : undefined}
        className={date === today ? 'is-today' : ''} aria-label={`${date} 할 일로 이동`}
        onClick={() => {
          props.onSelectDate(date);
          document.getElementById(`agenda-${date}`)?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
        }}>
        <span>{weekdays[index]}</span><strong>{Number(date.slice(-2))}</strong>
        <small>{items.length || '—'}</small>
      </button>)}
    </nav>
    <div className="week-grid">
      {dayGroups.map(({ date: key, items: dayItems }, index) => {
        const [year, month, day] = key.split('-').map(Number);
        return <article key={key} id={`agenda-${key}`} role="region" aria-label={`${year}년 ${month}월 ${day}일 할 일`}
          aria-current={key === props.selectedDate ? 'date' : undefined}
          className={`week-day week-todo-column${dayItems.length === 0 ? ' is-empty' : ''}${key === props.selectedDate ? ' selected-day' : ''}${hoveredDate === key ? ' is-drop-hovered' : ''}`}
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
            <span className="week-day-name">{weekdays[index]}요일{key === today ? ' · 오늘' : ''}</span>
            <div className="week-day-date-row">
              <button className="day-number" type="button"
                aria-label={`${year}년 ${month}월 ${day}일 선택`}
                onClick={() => props.onSelectDate(key)}>{month}.{day}</button>
              <button className="week-add-todo" type="button" aria-label={`${year}년 ${month}월 ${day}일 새 할 일`}
                onClick={() => props.onCreate(key)}>＋</button>
            </div>
          </header>
          <DayTodoList date={key} items={dayItems} onToggle={props.onToggle}
            draggedItemKey={draggedItemKey} onDraggedItemChange={(itemKey) => {
              setDraggedItemKey(itemKey);
              setTodoDragging(Boolean(itemKey));
            }}
            onContextMenu={props.onContextMenu}
            onSelect={(item) => props.onSelectItem(item, key)}
            onDropItem={(itemKey) => props.onDropItem?.(itemKey, key)}
            onReorder={(draggedKey, insertionIndex) => props.onReorder?.(draggedKey, key, insertionIndex)} />
        </article>;
      })}
    </div>
  </section>;
}

function calendarDragKey(event: DragEvent) {
  return event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
}
