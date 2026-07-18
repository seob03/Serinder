import type { CalendarItem } from '../api/calendar';
import { addDaysToDateKey, itemsForDate } from './CalendarBoard';
import { CALENDAR_DRAG_TYPE, calendarItemKey, formatItemTimeRange, sortItemsForDate } from '../todos/todoScheduling';

interface WeekBoardProps {
  weekStart: string;
  transitionDirection?: 'up' | 'down';
  items: CalendarItem[];
  selectedDate: string;
  onPrevious(): void;
  onNext(): void;
  onThisWeek(): void;
  onShowMonth(): void;
  onSelectDate(date: string): void;
  onSelectItem(item: CalendarItem, renderedDate: string): void;
  onDropItem?(itemKey: string, date: string): void;
  onReorder?(draggedKey: string, targetKey: string, date: string): void;
}

const weekdays = ['일', '월', '화', '수', '목', '금', '토'];

export function WeekBoard(props: WeekBoardProps) {
  const days = Array.from({ length: 7 }, (_, index) => addDaysToDateKey(props.weekStart, index));
  const weekEnd = days[6];

  return <section className={`calendar-board week-board week-board-${props.transitionDirection ?? 'down'}`} aria-label="주간 달력">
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
        const dayItems = sortItemsForDate(itemsForDate(props.items, key), key);
        return <article key={key} aria-label={`${key} Todo 놓기`}
          className={`week-day${key === props.selectedDate ? ' selected-day' : ''}`}
          onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }}
          onDrop={(event) => { event.preventDefault(); props.onDropItem?.(event.dataTransfer.getData(CALENDAR_DRAG_TYPE), key); }}>
          <header className="week-day-header">
            <span>{weekdays[index]}</span>
            <button className="day-number" type="button"
              aria-label={`${year}년 ${month}월 ${day}일 선택`}
              onClick={() => props.onSelectDate(key)}>{day}</button>
          </header>
          <div className="day-items">
            {dayItems.map((item) => <button key={`${item.type}-${item.id}`} type="button" draggable
              aria-label={item.title}
              className={`calendar-chip${item.completed ? ' completed' : ''}`}
              style={{ '--item-color': item.color } as React.CSSProperties}
              onDragStart={(event) => {
                event.dataTransfer.effectAllowed = 'move';
                event.dataTransfer.setData(CALENDAR_DRAG_TYPE, calendarItemKey(item));
              }}
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => {
                event.preventDefault(); event.stopPropagation();
                props.onReorder?.(event.dataTransfer.getData(CALENDAR_DRAG_TYPE), calendarItemKey(item), key);
              }}
              onClick={() => props.onSelectItem(item, key)}>
              {item.important && <span aria-label="중요">★ </span>}{item.title}
              <small>{formatItemTimeRange(item)}</small>
            </button>)}
          </div>
        </article>;
      })}
    </div>
  </section>;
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
