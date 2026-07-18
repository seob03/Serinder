import type { CalendarItem } from '../api/calendar';
import { itemsForDate, localDateKey } from './CalendarBoard';

interface WeekBoardProps {
  weekStart: Date;
  items: CalendarItem[];
  selectedDate: string;
  onPrevious(): void;
  onNext(): void;
  onThisWeek(): void;
  onShowMonth(): void;
  onSelectDate(date: string): void;
  onSelectItem(item: CalendarItem): void;
}

const weekdays = ['일', '월', '화', '수', '목', '금', '토'];

export function WeekBoard(props: WeekBoardProps) {
  const days = Array.from({ length: 7 }, (_, index) => addDays(props.weekStart, index));
  const weekEnd = days[6];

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
      {days.map((date, index) => {
        const key = localDateKey(date);
        const dayItems = itemsForDate(props.items, key);
        return <article key={key} className={`week-day${key === props.selectedDate ? ' selected-day' : ''}`}>
          <header className="week-day-header">
            <span>{weekdays[index]}</span>
            <button className="day-number" type="button"
              aria-label={`${date.getFullYear()}년 ${date.getMonth() + 1}월 ${date.getDate()}일 선택`}
              onClick={() => props.onSelectDate(key)}>{date.getDate()}</button>
          </header>
          <div className="day-items">
            {dayItems.map((item) => <button key={`${item.type}-${item.id}`} type="button"
              className={`calendar-chip${item.completed ? ' completed' : ''}`}
              style={{ '--item-color': item.color } as React.CSSProperties}
              onClick={() => props.onSelectItem(item)}>{item.title}</button>)}
          </div>
        </article>;
      })}
    </div>
  </section>;
}

function addDays(date: Date, days: number) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
}

function weekLabel(start: Date, end: Date) {
  if (start.getFullYear() !== end.getFullYear()) {
    return `${start.getFullYear()}년 ${start.getMonth() + 1}월 ${start.getDate()}일 – ${end.getFullYear()}년 ${end.getMonth() + 1}월 ${end.getDate()}일`;
  }
  if (start.getMonth() !== end.getMonth()) {
    return `${start.getFullYear()}년 ${start.getMonth() + 1}월 ${start.getDate()}일 – ${end.getMonth() + 1}월 ${end.getDate()}일`;
  }
  return `${start.getFullYear()}년 ${start.getMonth() + 1}월 ${start.getDate()}일 – ${end.getDate()}일`;
}
