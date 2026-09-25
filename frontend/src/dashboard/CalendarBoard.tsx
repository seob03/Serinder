import { useEffect, useState } from 'react';
import type { CalendarItem } from '../api/calendar';
import { CALENDAR_DRAG_TYPE } from '../todos/todoScheduling';
import { OverflowTitle } from './OverflowTitle';

interface CalendarBoardProps {
  month: Date;
  items: CalendarItem[];
  selectedDate: string;
  onPrevious(): void;
  onNext(): void;
  onToday(): void;
  onExpandWeek(): void;
  onSelectDate(date: string): void;
  onSelectItem(item: CalendarItem): void;
  onDropItem?(itemKey: string, date: string): void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
}

export function CalendarBoard(props: CalendarBoardProps) {
  const [todoDragging, setTodoDragging] = useState(false);
  const [hoveredDate, setHoveredDate] = useState<string | null>(null);
  const { month, items, selectedDate } = props;
  const days = monthCells(month);
  const today = seoulDateKey(new Date().toISOString());

  useEffect(() => {
    const start = (event: globalThis.DragEvent) => {
      if (hasCalendarDrag(event.dataTransfer)) setTodoDragging(true);
    };
    const clear = () => {
      setTodoDragging(false);
      setHoveredDate(null);
    };
    document.addEventListener('dragstart', start);
    document.addEventListener('dragend', clear, true);
    document.addEventListener('drop', clear, true);
    return () => {
      document.removeEventListener('dragstart', start);
      document.removeEventListener('dragend', clear, true);
      document.removeEventListener('drop', clear, true);
    };
  }, []);

  return <section className="calendar-board" aria-label="월간 달력">
    <header className="calendar-toolbar">
      <div className="month-controls">
        <button type="button" aria-label="이전 달" onClick={props.onPrevious}>‹</button>
        <button type="button" aria-label="다음 달" onClick={props.onNext}>›</button>
        <button type="button" onClick={props.onToday}>오늘</button>
      </div>
      <h2>{month.getFullYear()}년 {month.getMonth() + 1}월</h2>
      <button className="calendar-view-toggle" type="button" onClick={props.onExpandWeek}>주간 확대</button>
    </header>
    <div className="weekday-row" aria-hidden="true">
      {['일', '월', '화', '수', '목', '금', '토'].map((day) => <span key={day}>{day}</span>)}
    </div>
    <div className="month-grid" style={{ '--month-weeks': days.length / 7 } as React.CSSProperties}>
      {days.map((date) => {
        const key = localDateKey(date);
        const dayItems = itemsForDate(items, key);
        const chips = monthChips(dayItems);
        const outside = date.getMonth() !== month.getMonth();
        return <div key={key} aria-label={`${key} Todo 놓기`}
          className={`day-cell${outside ? ' outside-month' : ''}${key === today ? ' is-today' : ''}${key === selectedDate ? ' selected-day' : ''}${hoveredDate === key ? ' is-drop-hovered' : ''}`}
          data-drop-eligible={todoDragging} data-drop-hovered={hoveredDate === key}
          onDragEnter={(event) => {
            if (!todoDragging && !hasCalendarDrag(event.dataTransfer)) return;
            event.preventDefault();
            setTodoDragging(true);
            setHoveredDate(key);
          }}
          onDragLeave={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null)
              && hoveredDate === key) setHoveredDate(null);
          }}
          onDragOver={(event) => {
            if (!todoDragging && !hasCalendarDrag(event.dataTransfer)) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = 'move';
            setTodoDragging(true);
            setHoveredDate(key);
          }}
          onDrop={(event) => {
            event.preventDefault();
            props.onDropItem?.(event.dataTransfer.getData(CALENDAR_DRAG_TYPE), key);
            setTodoDragging(false);
            setHoveredDate(null);
          }}>
          <button className="day-number" type="button" aria-label={`${date.getFullYear()}년 ${date.getMonth() + 1}월 ${date.getDate()}일 선택`}
            onClick={() => props.onSelectDate(key)}>{date.getDate()}</button>
          <div className="day-items">
            {chips.slice(0, 3).map((chip) => <button key={chip.key} type="button"
              aria-label={chip.ariaLabel}
              className={`calendar-chip${chip.completed ? ' completed' : ''}`} style={{ '--item-color': chip.color } as React.CSSProperties}
              onContextMenu={(event) => {
                if (!chip.item) return;
                event.preventDefault();
                props.onContextMenu?.(chip.item, event.clientX, event.clientY);
              }}
              onClick={() => chip.item ? props.onSelectItem(chip.item) : props.onSelectDate(key)}>
              <OverflowTitle text={chip.title} /></button>)}
            {chips.length > 3 && <button className="overflow-count" type="button" aria-label={`${key} 숨겨진 일정 ${chips.length - 3}개 보기`} onClick={() => props.onSelectDate(key)}>외 {chips.length - 3}개</button>}
          </div>
        </div>;
      })}
    </div>
  </section>;
}

function hasCalendarDrag(dataTransfer: DataTransfer | null) {
  if (!dataTransfer) return false;
  return Array.from(dataTransfer.types ?? []).includes(CALENDAR_DRAG_TYPE)
    || (typeof dataTransfer.getData === 'function' && Boolean(dataTransfer.getData(CALENDAR_DRAG_TYPE)));
}

interface MonthChip {
  key: string;
  title: string;
  color: string;
  completed: boolean;
  ariaLabel?: string;
  item?: CalendarItem;
}

function monthChips(items: CalendarItem[]): MonthChip[] {
  const importedByCourse = new Map<string, CalendarItem[]>();
  items.forEach((item) => {
    if (item.type === 'IMPORTED_EVENT' && item.courseId) {
      importedByCourse.set(item.courseId, [...(importedByCourse.get(item.courseId) ?? []), item]);
    }
  });

  const emittedCourses = new Set<string>();
  return items.flatMap((item): MonthChip[] => {
    if (item.type !== 'IMPORTED_EVENT' || !item.courseId) return [itemChip(item)];
    if (emittedCourses.has(item.courseId)) return [];
    emittedCourses.add(item.courseId);
    const group = importedByCourse.get(item.courseId) ?? [item];
    if (group.length === 1) return [itemChip(item)];
    const completed = group.every((groupItem) => groupItem.completed);
    return [{
      key: `course-${item.courseId}`,
      title: `${item.courseName ?? item.title} · ${group.length}개`,
      color: item.color,
      completed,
      ariaLabel: `${item.courseName ?? item.title} · ${group.length}개, ${completed ? '전체 완료' : '미완료 포함'}`,
    }];
  });
}

function itemChip(item: CalendarItem): MonthChip {
  return {
    key: `${item.type}-${item.id}`,
    title: item.title,
    color: item.color,
    completed: item.completed,
    item,
  };
}

export function localDateKey(date: Date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

export function seoulDateKey(value: string) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(new Date(value));
  const part = (type: string) => parts.find((entry) => entry.type === type)?.value;
  return `${part('year')}-${part('month')}-${part('day')}`;
}

export function addDaysToDateKey(date: string, days: number) {
  const [year, month, day] = date.split('-').map(Number);
  const shifted = new Date(Date.UTC(year, month - 1, day + days));
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, '0')}-${String(shifted.getUTCDate()).padStart(2, '0')}`;
}

export function startOfWeekKey(date: string) {
  const [year, month, day] = date.split('-').map(Number);
  return addDaysToDateKey(date, -new Date(Date.UTC(year, month - 1, day)).getUTCDay());
}

export function seoulMidnight(date: string) {
  return new Date(`${date}T00:00:00+09:00`);
}

export function itemsForDate(items: CalendarItem[], date: string) {
  return items.filter((item) => itemOccursOnDate(item, date));
}

export function itemOccursOnDate(item: CalendarItem, date: string) {
  return seoulDateKey(item.startsAt) === date;
}

function monthCells(month: Date) {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const start = new Date(month.getFullYear(), month.getMonth(), 1 - first.getDay());
  const lastDay = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const cellCount = Math.ceil((first.getDay() + lastDay) / 7) * 7;
  return Array.from({ length: cellCount }, (_, index) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + index));
}
