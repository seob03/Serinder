import type { CalendarItem } from '../api/calendar';
import { addDaysToDateKey, itemsForDate, localDateKey, monthCells, seoulDateKey } from './calendarDates';

interface MiniCalendarProps {
  month: Date;
  items: CalendarItem[];
  selectedDate: string | null;
  visibleWeekStart: string;
  onPrevious(): void;
  onNext(): void;
  onToday(): void;
  onSelectDate(date: string): void;
}

const WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토'];

export function MiniCalendar(props: MiniCalendarProps) {
  const { month, items, selectedDate } = props;
  const cells = monthCells(month);
  const today = seoulDateKey(new Date().toISOString());
  const visibleWeekEnd = addDaysToDateKey(props.visibleWeekStart, 6);
  const label = `${month.getFullYear()}년 ${month.getMonth() + 1}월`;

  return <section className="mini-calendar" aria-label="날짜 탐색">
    <header className="mini-calendar-header">
      <h2>{label}</h2>
      <div className="mini-calendar-controls">
        <button type="button" aria-label="이전 달" onClick={props.onPrevious}>‹</button>
        <button type="button" onClick={props.onToday}>오늘</button>
        <button type="button" aria-label="다음 달" onClick={props.onNext}>›</button>
      </div>
    </header>
    <div className="mini-calendar-weekdays" aria-hidden="true">
      {WEEKDAYS.map((weekday) => <span key={weekday}>{weekday}</span>)}
    </div>
    <div className="mini-calendar-grid" role="grid" aria-label={`${label} 미니 달력`}>
      {cells.map((date) => {
        const key = localDateKey(date);
        const count = itemsForDate(items, key).length;
        const outside = date.getMonth() !== month.getMonth();
        const inVisibleWeek = key >= props.visibleWeekStart && key <= visibleWeekEnd;
        const cellClassName = [
          inVisibleWeek && 'is-visible-week',
          key === props.visibleWeekStart && 'is-week-start',
          key === visibleWeekEnd && 'is-week-end',
        ].filter(Boolean).join(' ');
        return <div role="gridcell" key={key} className={cellClassName}>
          <button type="button"
            className={`${outside ? 'outside-month ' : ''}${key === today ? 'is-today' : ''}`.trim()}
            aria-label={`${date.getFullYear()}년 ${date.getMonth() + 1}월 ${date.getDate()}일, ${count ? `일정 ${count}개` : '일정 없음'}`}
            aria-pressed={key === selectedDate}
            onClick={() => props.onSelectDate(key)}>
            <span>{date.getDate()}</span>
            {count > 0 && <small aria-hidden="true">{count}</small>}
          </button>
        </div>;
      })}
    </div>
  </section>;
}
