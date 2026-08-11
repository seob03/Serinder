import { useMemo, useRef, useState, type CSSProperties, type DragEvent, type PointerEvent } from 'react';
import type { CalendarItem, ScheduleInput } from '../api/calendar';
import { addDaysToDateKey, seoulDateKey } from '../dashboard/CalendarBoard';
import {
  buildPlan,
  ddayLabel,
  layoutOverlaps,
  minutesFromPlannedInstant,
  SCHEDULER_END_MINUTES,
  SCHEDULER_SLOT_MINUTES,
  SCHEDULER_START_MINUTES,
  snapMinutes,
} from './schedulerLayout';

const DRAG_TYPE = 'application/x-serinder-scheduler-item';
const SLOT_HEIGHT = 42;
const DAY_NAMES = ['일', '월', '화', '수', '목', '금', '토'];

interface WeeklySchedulerProps {
  weekDates: string[];
  items: CalendarItem[];
  loading: boolean;
  error: string;
  onPreviousWeek(): void;
  onCurrentWeek(): void;
  onNextWeek(): void;
  onUpdatePlan(item: CalendarItem, plan: ScheduleInput): void;
}

export function WeeklyScheduler(props: WeeklySchedulerProps) {
  const [draggedKey, setDraggedKey] = useState<string | null>(null);
  const [trayActive, setTrayActive] = useState(false);
  const today = seoulDateKey(new Date().toISOString());
  const planned = props.items.filter((item) => item.plannedStartAt && item.plannedEndAt);
  const unplanned = props.items.filter((item) => !item.plannedStartAt || !item.plannedEndAt);
  const rangeLabel = `${shortDate(props.weekDates[0])} – ${shortDate(props.weekDates[6])}`;

  const groupedUnplanned = useMemo(() => props.weekDates.map((date) => ({
    date,
    items: unplanned.filter((item) => (item.scheduledDate ?? seoulDateKey(item.startsAt)) === date),
  })).filter((group) => group.items.length), [props.weekDates, unplanned]);

  const findDragged = (event: DragEvent) => {
    const key = event.dataTransfer.getData(DRAG_TYPE) || draggedKey;
    return props.items.find((item) => itemKey(item) === key);
  };

  return <div className="weekly-scheduler">
    <aside className={`scheduler-tray${trayActive ? ' is-drop-active' : ''}`}
      onDragOver={(event) => { event.preventDefault(); setTrayActive(true); }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setTrayActive(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        const item = findDragged(event);
        if (item?.plannedStartAt) props.onUpdatePlan(item, { plannedStartAt: null, plannedEndAt: null });
        setTrayActive(false); setDraggedKey(null);
      }}>
      <div className="scheduler-week-switcher" aria-label="주차 이동">
        <button type="button" aria-label="이전 주" onClick={props.onPreviousWeek}>‹</button>
        <button className="scheduler-week-current" type="button" onClick={props.onCurrentWeek}>
          <span>{rangeLabel}</span><small>이번 주로 이동</small>
        </button>
        <button type="button" aria-label="다음 주" onClick={props.onNextWeek}>›</button>
      </div>
      <header className="scheduler-tray-heading">
        <div><span className="eyebrow">WEEKLY PLAN</span><h2>미배치 Todo</h2></div>
        <span>{unplanned.length}</span>
      </header>
      <div className="scheduler-unplanned-list">
        {props.loading && <p className="scheduler-state">불러오는 중…</p>}
        {!props.loading && groupedUnplanned.length === 0
          && <p className="scheduler-state">이번 주 Todo를 모두 배치했어요.</p>}
        {groupedUnplanned.map((group) => <section key={group.date} className="scheduler-date-group">
          <h3>{dateHeading(group.date, today)}</h3>
          {group.items.map((item) => <UnplannedCard key={itemKey(item)} item={item} today={today}
            onDragStart={(event) => {
              event.dataTransfer.setData(DRAG_TYPE, itemKey(item));
              event.dataTransfer.effectAllowed = 'move';
              setDraggedKey(itemKey(item));
            }} onDragEnd={() => { setDraggedKey(null); setTrayActive(false); }} />)}
        </section>)}
      </div>
      {props.error && <p className="scheduler-error" role="alert">{props.error}</p>}
    </aside>

    <section className="scheduler-grid-section" aria-label="주간 시간표">
      <div className="scheduler-day-headers">
        <span aria-hidden="true" />
        {props.weekDates.map((date, index) => <div key={date} className={date === today ? 'is-today' : ''}>
          <span>{DAY_NAMES[index]}</span><strong>{Number(date.slice(-2))}</strong>
          {date === today && <small>오늘</small>}
        </div>)}
      </div>
      <div className="scheduler-scroll">
        <div className="scheduler-time-axis">
          {timeLabels().map(({ minute, label }) => <span key={minute}
            style={{ top: minuteOffset(minute) }}>{label}</span>)}
        </div>
        <div className="scheduler-days">
          {props.weekDates.map((date) => <DayLane key={date} date={date} today={today}
            items={planned.filter((item) => item.plannedStartAt
              && seoulDateKey(item.plannedStartAt) === date)}
            onDragStart={(item, event) => {
              event.dataTransfer.setData(DRAG_TYPE, itemKey(item));
              event.dataTransfer.effectAllowed = 'move';
              setDraggedKey(itemKey(item));
            }}
            onDragEnd={() => { setDraggedKey(null); setTrayActive(false); }}
            onDrop={(event, minutes) => {
              const item = findDragged(event);
              if (!item) return;
              const duration = item.plannedStartAt && item.plannedEndAt
                ? (Date.parse(item.plannedEndAt) - Date.parse(item.plannedStartAt)) / 60_000 : 60;
              props.onUpdatePlan(item, buildPlan(date, minutes, duration));
              setDraggedKey(null);
            }}
            onResize={(item, minutes) => {
              if (!item.plannedStartAt) return;
              const start = minutesFromPlannedInstant(item.plannedStartAt);
              props.onUpdatePlan(item, buildPlan(date, start, minutes - start));
            }} />)}
          {todayLine(props.weekDates, today)}
        </div>
      </div>
    </section>
  </div>;
}

function UnplannedCard({ item, today, onDragStart, onDragEnd }: {
  item: CalendarItem; today: string;
  onDragStart(event: DragEvent<HTMLDivElement>): void; onDragEnd(): void;
}) {
  return <div className="scheduler-unplanned-card" draggable onDragStart={onDragStart} onDragEnd={onDragEnd}
    style={{ '--item-color': item.color } as CSSProperties}>
    <div><strong>{item.title}</strong><span>{item.courseName ?? '미분류•기타'}</span></div>
    <em>{ddayForItem(item, today)}</em>
  </div>;
}

function DayLane({ date, today, items, onDrop, onDragStart, onDragEnd, onResize }: {
  date: string; today: string; items: CalendarItem[];
  onDrop(event: DragEvent<HTMLDivElement>, minutes: number): void;
  onDragStart(item: CalendarItem, event: DragEvent<HTMLDivElement>): void;
  onDragEnd(): void; onResize(item: CalendarItem, endMinutes: number): void;
}) {
  const laneRef = useRef<HTMLDivElement>(null);
  const layout = layoutOverlaps(items.map((item) => ({ id: itemKey(item),
    start: minutesFromPlannedInstant(item.plannedStartAt!),
    end: minutesFromPlannedInstant(item.plannedEndAt!),
  })));
  return <div ref={laneRef} aria-label={`${date} 시간 배치`}
    className={`scheduler-day-lane${date === today ? ' is-today' : ''}`}
    onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }}
    onDrop={(event) => {
      event.preventDefault();
      const rect = event.currentTarget.getBoundingClientRect();
      const pointerY = Number.isFinite(event.clientY) ? event.clientY : rect.top;
      const minutes = SCHEDULER_START_MINUTES
        + ((pointerY - rect.top) / SLOT_HEIGHT) * SCHEDULER_SLOT_MINUTES;
      onDrop(event, snapMinutes(minutes));
    }}>
    {items.map((item) => {
      const start = minutesFromPlannedInstant(item.plannedStartAt!);
      const end = minutesFromPlannedInstant(item.plannedEndAt!);
      const position = layout.get(itemKey(item)) ?? { lane: 0, laneCount: 1 };
      const width = 100 / position.laneCount;
      return <div key={itemKey(item)} className="scheduler-block" draggable
        onDragStart={(event) => onDragStart(item, event)} onDragEnd={onDragEnd}
        style={{
          '--item-color': item.color,
          top: minuteOffset(start), height: Math.max(SLOT_HEIGHT, (end - start) / 30 * SLOT_HEIGHT),
          left: `calc(${position.lane * width}% + 0.2rem)`,
          width: `calc(${width}% - 0.4rem)`,
        } as CSSProperties}>
        <span>{timeText(start)}–{timeText(end)}</span><strong>{item.title}</strong>
        <small>{item.courseName ?? '미분류•기타'} · {ddayForItem(item, today)}</small>
        {isOverdue(item, date) && <em>마감 이후 계획</em>}
        <ResizeHandle item={item} start={start} end={end} onResize={onResize} />
      </div>;
    })}
  </div>;
}

function ResizeHandle({ item, start, end, onResize }: {
  item: CalendarItem; start: number; end: number; onResize(item: CalendarItem, endMinutes: number): void;
}) {
  function begin(event: PointerEvent<HTMLButtonElement>) {
    event.preventDefault(); event.stopPropagation();
    const originY = event.clientY;
    const block = event.currentTarget.parentElement;
    const move = (pointer: globalThis.PointerEvent) => {
      const delta = Math.round((pointer.clientY - originY) / SLOT_HEIGHT) * 30;
      block?.style.setProperty('height',
        `${Math.max(SLOT_HEIGHT, (Math.max(start + 30, end + delta) - start) / 30 * SLOT_HEIGHT)}px`);
    };
    const finish = (pointer: globalThis.PointerEvent) => {
      const delta = Math.round((pointer.clientY - originY) / SLOT_HEIGHT) * 30;
      onResize(item, Math.min(SCHEDULER_END_MINUTES, Math.max(start + 30, end + delta)));
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', finish);
    };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', finish);
  }
  return <button type="button" className="scheduler-resize-handle" aria-label={`${item.title} 길이 조절`}
    onPointerDown={begin}><span /></button>;
}

function itemKey(item: CalendarItem) { return `${item.type}:${item.id}`; }
function minuteOffset(minutes: number) { return (minutes - SCHEDULER_START_MINUTES) / 30 * SLOT_HEIGHT; }
function timeText(minutes: number) { return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`; }
function timeLabels() { return Array.from({ length: 15 }, (_, i) => ({ minute: (8 + i) * 60, label: `${8 + i}:00` })); }
function shortDate(date: string) { return `${Number(date.slice(5, 7))}월 ${Number(date.slice(8))}일`; }
function dateHeading(date: string, today: string) {
  const index = new Date(`${date}T00:00:00Z`).getUTCDay();
  return `${date === today ? '오늘 · ' : ''}${Number(date.slice(5, 7))}월 ${Number(date.slice(8))}일 ${DAY_NAMES[index]}요일`;
}
function deadlineKey(item: CalendarItem) {
  if (item.endsAt) {
    const end = seoulDateKey(item.endsAt);
    return item.allDay ? addDaysToDateKey(end, -1) : end;
  }
  return seoulDateKey(item.originalStartsAt ?? item.startsAt);
}
function ddayForItem(item: CalendarItem, today: string) { return ddayLabel(deadlineKey(item), today); }
function isOverdue(item: CalendarItem, plannedDate: string) { return plannedDate > deadlineKey(item); }
function todayLine(weekDates: string[], today: string) {
  const dayIndex = weekDates.indexOf(today);
  if (dayIndex < 0) return null;
  const now = new Date();
  const minutes = Number(new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit',
    minute: '2-digit', hourCycle: 'h23' }).format(now).replace(':', ''));
  const hour = Math.floor(minutes / 100); const minute = minutes % 100; const value = hour * 60 + minute;
  if (value < SCHEDULER_START_MINUTES || value > SCHEDULER_END_MINUTES) return null;
  return <span className="scheduler-now-line" aria-label="현재 시각"
    style={{ top: minuteOffset(value), left: `${dayIndex / 7 * 100}%`, width: `${100 / 7}%` }} />;
}
