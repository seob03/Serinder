import type { CalendarItem } from '../api/calendar';

interface CalendarBoardProps {
  month: Date;
  items: CalendarItem[];
  selectedDate: string;
  onPrevious(): void;
  onNext(): void;
  onToday(): void;
  onSelectDate(date: string): void;
  onSelectItem(item: CalendarItem): void;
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
    </header>
    <div className="weekday-row" aria-hidden="true">
      {['일', '월', '화', '수', '목', '금', '토'].map((day) => <span key={day}>{day}</span>)}
    </div>
    <div className="month-grid">
      {days.map((date) => {
        const key = localDateKey(date);
        const dayItems = itemsForDate(items, key);
        const outside = date.getMonth() !== month.getMonth();
        return <div key={key} className={`day-cell${outside ? ' outside-month' : ''}${key === selectedDate ? ' selected-day' : ''}`}>
          <button className="day-number" type="button" aria-label={`${date.getFullYear()}년 ${date.getMonth() + 1}월 ${date.getDate()}일 선택`}
            onClick={() => props.onSelectDate(key)}>{date.getDate()}</button>
          <div className="day-items">
            {dayItems.slice(0, 3).map((item) => <button key={`${item.type}-${item.id}`} type="button"
              className={`calendar-chip${item.completed ? ' completed' : ''}`} style={{ '--item-color': item.color } as React.CSSProperties}
              onClick={() => props.onSelectItem(item)}>{item.title}</button>)}
            {dayItems.length > 3 && <span className="overflow-count">외 {dayItems.length - 3}개</span>}
          </div>
        </div>;
      })}
    </div>
  </section>;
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
