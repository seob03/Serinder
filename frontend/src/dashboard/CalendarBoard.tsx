import type { ReactNode } from 'react';
import type { CalendarItem } from '../api/calendar';
import { CALENDAR_DRAG_TYPE } from '../todos/todoScheduling';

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
  toolbarAction?: ReactNode;
}

export function CalendarBoard(props: CalendarBoardProps) {
  const { month, items, selectedDate } = props;
  const days = monthCells(month);
  return <section className="calendar-board" aria-label="월간 달력">
    <header className="calendar-toolbar">
      <div className="month-controls">
        <button type="button" aria-label="이전 달" onClick={props.onPrevious}>‹</button>
        <button type="button" aria-label="다음 달" onClick={props.onNext}>›</button>
        <button type="button" onClick={props.onToday}>오늘</button>
      </div>
      <h2>{month.getFullYear()}년 {month.getMonth() + 1}월</h2>
      <div className="calendar-toolbar-actions">
        <button className="calendar-view-toggle" type="button" onClick={props.onExpandWeek}>주간 확대</button>
        {props.toolbarAction}
      </div>
    </header>
    <div className="weekday-row" aria-hidden="true">
      {['일', '월', '화', '수', '목', '금', '토'].map((day) => <span key={day}>{day}</span>)}
    </div>
    <div className="month-grid">
      {days.map((date) => {
        const key = localDateKey(date);
        const dayItems = itemsForDate(items, key);
        const chips = monthChips(dayItems);
        const outside = date.getMonth() !== month.getMonth();
        return <div key={key} aria-label={`${key} Todo 놓기`}
          className={`day-cell${outside ? ' outside-month' : ''}${key === selectedDate ? ' selected-day' : ''}`}
          onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }}
          onDrop={(event) => { event.preventDefault(); props.onDropItem?.(event.dataTransfer.getData(CALENDAR_DRAG_TYPE), key); }}>
          <button className="day-number" type="button" aria-label={`${date.getFullYear()}년 ${date.getMonth() + 1}월 ${date.getDate()}일 선택`}
            onClick={() => props.onSelectDate(key)}>{date.getDate()}</button>
          <div className="day-items">
            {chips.slice(0, 3).map((chip) => <button key={chip.key} type="button"
              aria-label={chip.ariaLabel}
              className={`calendar-chip${chip.completed ? ' completed' : ''}`} style={{ '--item-color': chip.color } as React.CSSProperties}
              onClick={() => chip.item ? props.onSelectItem(chip.item) : props.onSelectDate(key)}>
              {chip.item?.important && <span aria-label="중요">★ </span>}{chip.title}</button>)}
            {chips.length > 3 && <span className="overflow-count">외 {chips.length - 3}개</span>}
          </div>
        </div>;
      })}
    </div>
  </section>;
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
  const startsOn = seoulDateKey(item.startsAt);
  if (!item.endsAt) return startsOn === date;

  const endsOn = seoulDateKey(item.endsAt);
  const inclusiveEnd = item.allDay ? dateKeyBefore(endsOn) : endsOn;
  return startsOn <= date && date <= inclusiveEnd;
}

function dateKeyBefore(date: string) {
  const [year, month, day] = date.split('-').map(Number);
  return localDateKey(new Date(year, month - 1, day - 1));
}

function monthCells(month: Date) {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const start = new Date(month.getFullYear(), month.getMonth(), 1 - first.getDay());
  return Array.from({ length: 42 }, (_, index) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + index));
}
