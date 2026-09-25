import { useEffect, useMemo, useRef, useState, type CSSProperties, type DragEvent,
  type KeyboardEvent as ReactKeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import type { CalendarItem, ScheduleInput } from '../api/calendar';
import { addDaysToDateKey, seoulDateKey } from '../dashboard/CalendarBoard';
import { ChevronIcon } from '../dashboard/Icons';
import { ContextHelp } from '../shell/ContextHelp';
import { CalendarModeTabs, type CalendarMode } from '../dashboard/CalendarModeTabs';
import { WeekNavigator } from '../dashboard/WeekNavigator';
import { weekRangeLabel } from '../dashboard/weekRangeLabel';
import { useCardAsDragPreview } from '../dashboard/dragPreview';
import {
  clampSidebarWidth, DEFAULT_SIDEBAR_WIDTH, MAX_SIDEBAR_WIDTH, MIN_SIDEBAR_WIDTH,
  readSidebarWidth, SIDEBAR_WIDTH_STORAGE_KEY,
} from '../dashboard/sidebarSizing';
import { CALENDAR_DRAG_TYPE } from '../todos/todoScheduling';
import {
  buildPlan,
  ddayLabel,
  layoutOverlaps,
  minutesFromPlannedInstant,
  plannedMinutesRange,
  planStartFromPointer,
  SCHEDULER_DEFAULT_DURATION,
  SCHEDULER_END_MINUTES,
  SCHEDULER_SLOT_MINUTES,
  SCHEDULER_START_MINUTES,
} from './schedulerLayout';

const DRAG_TYPE = 'application/x-serinder-scheduler-item';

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
  onSelectItem(item: CalendarItem): void;
  mode: CalendarMode;
  onModeChange(mode: CalendarMode): void;
  railControl?: ReactNode;
}

interface SchedulerDragState {
  key: string;
  duration: number;
  grabOffsetMinutes: number;
  fromGrid: boolean;
  item: CalendarItem;
}

interface DropPreview {
  date: string;
  start: number;
  duration: number;
  color: string;
}

export function WeeklyScheduler(props: WeeklySchedulerProps) {
  const [density, setDensity] = useState<'compact' | 'comfortable'>('compact');
  const slotHeight = density === 'compact' ? 36 : 54;
  const [isMobile, setIsMobile] = useState(() => window.innerWidth <= 720);
  const [trayOpen, setTrayOpen] = useState(() => window.innerWidth > 720);
  useEffect(() => {
    const update = () => {
      const mobile = window.innerWidth <= 720;
      setIsMobile(mobile);
      if (mobile) setTrayOpen(false);
    };
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, []);
  const [dragState, setDragState] = useState<SchedulerDragState | null>(null);
  const dragStateRef = useRef<SchedulerDragState | null>(null);
  const [trayActive, setTrayActive] = useState(false);
  const [dropPreview, setDropPreview] = useState<DropPreview | null>(null);
  const [sidebarWidth, setSidebarWidth] = useState(readSidebarWidth);
  const [resizingSidebar, setResizingSidebar] = useState(false);
  const sidebarResizeOrigin = useRef<{ x: number; width: number } | null>(null);
  const today = seoulDateKey(new Date().toISOString());
  const planned = props.items.filter((item) => !item.inLibrary && item.plannedStartAt && item.plannedEndAt);
  const unplanned = props.items.filter((item) => !item.inLibrary && (!item.plannedStartAt || !item.plannedEndAt));
  const rangeLabel = weekRangeLabel(props.weekDates[0], props.weekDates[6]);

  const groupedUnplanned = useMemo(() => props.weekDates.map((date) => ({
    date,
    items: unplanned.filter((item) => (item.scheduledDate ?? seoulDateKey(item.startsAt)) === date),
  })).filter((group) => group.items.length), [props.weekDates, unplanned]);

  const findDragged = (event: DragEvent) => {
    const key = event.dataTransfer.getData(DRAG_TYPE) || event.dataTransfer.getData(CALENDAR_DRAG_TYPE)
      || dragStateRef.current?.key;
    return props.items.find((item) => itemKey(item) === key) ?? dragStateRef.current?.item;
  };

  function beginDrag(item: CalendarItem, event: DragEvent<HTMLElement>, fromGrid: boolean) {
    const duration = item.plannedStartAt && item.plannedEndAt
      ? (Date.parse(item.plannedEndAt) - Date.parse(item.plannedStartAt)) / 60_000
      : SCHEDULER_DEFAULT_DURATION;
    const rect = event.currentTarget.getBoundingClientRect();
    const pointerOffset = fromGrid && event.clientY > 0
      ? Math.max(0, Math.min(rect.height, event.clientY - rect.top))
      : 0;
    const next = {
      key: itemKey(item), duration,
      grabOffsetMinutes: pointerOffset / slotHeight * SCHEDULER_SLOT_MINUTES,
      fromGrid,
      item,
    };
    event.dataTransfer.setData(DRAG_TYPE, next.key);
    event.dataTransfer.effectAllowed = 'move';
    dragStateRef.current = next;
    setDragState(next);
  }

  function finishDrag() {
    dragStateRef.current = null;
    setDragState(null);
    setDropPreview(null);
    setTrayActive(false);
  }

  useEffect(() => {
    localStorage.setItem(SIDEBAR_WIDTH_STORAGE_KEY, String(sidebarWidth));
  }, [sidebarWidth]);

  useEffect(() => {
    if (!resizingSidebar) return undefined;
    function resize(event: globalThis.PointerEvent) {
      const origin = sidebarResizeOrigin.current;
      if (origin) setSidebarWidth(clampSidebarWidth(origin.width + event.clientX - origin.x));
    }
    function stop() {
      sidebarResizeOrigin.current = null;
      setResizingSidebar(false);
    }
    window.addEventListener('pointermove', resize);
    window.addEventListener('pointerup', stop);
    window.addEventListener('pointercancel', stop);
    return () => {
      window.removeEventListener('pointermove', resize);
      window.removeEventListener('pointerup', stop);
      window.removeEventListener('pointercancel', stop);
    };
  }, [resizingSidebar]);

  function startSidebarResize(event: PointerEvent<HTMLDivElement>) {
    event.preventDefault();
    sidebarResizeOrigin.current = { x: event.clientX, width: sidebarWidth };
    setResizingSidebar(true);
  }

  function resizeSidebarWithKeyboard(event: ReactKeyboardEvent<HTMLDivElement>) {
    const next = {
      ArrowLeft: sidebarWidth - 8, ArrowRight: sidebarWidth + 8,
      Home: MIN_SIDEBAR_WIDTH, End: MAX_SIDEBAR_WIDTH,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    setSidebarWidth(clampSidebarWidth(next));
  }

  const trayClass = [
    'scheduler-tray',
    trayOpen ? 'is-open' : 'is-collapsed',
    trayActive ? 'is-drop-active' : '',
    dragState?.fromGrid ? 'is-return-ready' : '',
  ].filter(Boolean).join(' ');

  return <div className={`weekly-scheduler${trayOpen ? '' : ' is-tray-collapsed'}`}
    style={{ '--scheduler-sidebar-width': `${sidebarWidth}px`,
      '--scheduler-slot-height': `${slotHeight}px`, '--scheduler-hour-height': `${slotHeight * 2}px`,
      '--scheduler-grid-height': `${(SCHEDULER_END_MINUTES - SCHEDULER_START_MINUTES) / 30 * slotHeight}px`,
    } as CSSProperties}
    data-density={density}
    data-sidebar-resizing={resizingSidebar}
    onDragStart={(event) => {
      if (dragStateRef.current) return;
      const key = event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
      const item = props.items.find((candidate) => itemKey(candidate) === key);
      if (!item) return;
      const next = { key, duration: SCHEDULER_DEFAULT_DURATION, grabOffsetMinutes: 0, fromGrid: false, item };
      dragStateRef.current = next;
      setDragState(next);
    }}>
    <aside id="scheduler-tray" className={trayClass}
      onDragOver={(event) => {
        if (!dragStateRef.current?.fromGrid) return;
        event.preventDefault();
        setTrayActive(true);
        setDropPreview(null);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setTrayActive(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        const item = findDragged(event);
        if (item?.plannedStartAt) props.onUpdatePlan(item, { plannedStartAt: null, plannedEndAt: null });
        finishDrag();
      }}>
      <button type="button" className="scheduler-tray-toggle"
        aria-label={`미배치 Todo 패널 ${trayOpen ? '닫기' : '열기'}`}
        aria-controls="scheduler-tray" aria-expanded={trayOpen}
        onClick={() => setTrayOpen((open) => !open)}>
        <ChevronIcon direction={trayOpen ? 'left' : 'right'} />
        {isMobile && <span>미배치 Todo {unplanned.length}개 {trayOpen ? '접기' : '펼치기'}</span>}
      </button>

      {trayOpen ? <>
        {props.railControl}
        <header className="scheduler-intro context-panel-header">
          <div className="context-eyebrow-row">
            <p className="eyebrow">TIME TABLE</p>
            <ContextHelp id="scheduler-intro-tooltip" label="Todo 시간표 안내">
              작성한 Todo를 바탕으로 한 주의 시간표를 만들 수 있어요. Todo를 잡고 직접 시간표에 옮겨보세요!
            </ContextHelp>
          </div>
          <h2>Todo 시간표</h2>
        </header>
        {!isMobile && <CalendarModeTabs value={props.mode} onChange={props.onModeChange} />}
        <header className="scheduler-tray-heading">
          <div><span className="eyebrow">UNSCHEDULED</span><h2>미배치 Todo</h2></div>
          <div className="scheduler-tray-meta">
            <button className="scheduler-scope-help" type="button"
              aria-label="미배치 Todo 표시 범위 안내"
              aria-describedby="scheduler-unplanned-scope-tooltip">
              <span aria-hidden="true">i</span>
              <span id="scheduler-unplanned-scope-tooltip" className="scheduler-scope-tooltip" role="tooltip"
                aria-label="미배치 Todo 안내 내용">
                현재 보고 있는 주의 미배치 Todo만 표시됩니다. 요일과 시간을 옮기면 캘린더와 Todo에도 함께 반영돼요.
              </span>
            </button>
            <span className="scheduler-unplanned-count">{unplanned.length}</span>
          </div>
        </header>
        <div className="scheduler-unplanned-list">
          {props.loading && <p className="scheduler-state">불러오는 중…</p>}
          {!props.loading && groupedUnplanned.length === 0
            && <p className="scheduler-state">이 주의 Todo를 모두 배치했어요.</p>}
          {groupedUnplanned.map((group) => <section key={group.date} className="scheduler-date-group">
            <h3>{dateHeading(group.date, today)}</h3>
            {group.items.map((item) => <UnplannedCard key={itemKey(item)} item={item} today={today}
              onSelect={() => props.onSelectItem(item)}
              onDragStart={(event) => beginDrag(item, event, false)} onDragEnd={finishDrag} />)}
          </section>)}
        </div>
        {props.error && <p className="scheduler-error" role="alert">{props.error}</p>}
      </> : null}
      {dragState?.fromGrid && <div className="scheduler-return-overlay" aria-hidden="true">
        <span>시간표에서 빼려면</span><strong>여기에 놓기</strong>
      </div>}
    </aside>
    {trayOpen && <div className="sidebar-resize-handle scheduler-sidebar-resize-handle" role="separator"
      aria-label="시간 배치 사이드바 너비 조절" aria-orientation="vertical"
      aria-valuemin={MIN_SIDEBAR_WIDTH} aria-valuemax={MAX_SIDEBAR_WIDTH} aria-valuenow={sidebarWidth}
      tabIndex={0} onPointerDown={startSidebarResize}
      onDoubleClick={() => setSidebarWidth(DEFAULT_SIDEBAR_WIDTH)} onKeyDown={resizeSidebarWithKeyboard} />}

    <section className="scheduler-grid-section" aria-label="주간 시간표">
      {(isMobile || !trayOpen) && <div className="scheduler-main-modes"><CalendarModeTabs value={props.mode} onChange={props.onModeChange} /></div>}
      <header className="week-board-toolbar week-navigation-header scheduler-week-header">
        <WeekNavigator label={rangeLabel}
          onPrevious={props.onPreviousWeek} onCurrent={props.onCurrentWeek} onNext={props.onNextWeek} />
        <div className="scheduler-density" role="group" aria-label="시간표 간격">
          <button type="button" aria-pressed={density === 'compact'} onClick={() => setDensity('compact')}>촘촘하게</button>
          <button type="button" aria-pressed={density === 'comfortable'} onClick={() => setDensity('comfortable')}>여유롭게</button>
        </div>
      </header>
      <p className="scheduler-purpose">실제로 할 시간을 배치하세요. Todo의 마감일은 그대로 유지돼요.</p>
      <div className="scheduler-scroll">
        <div className="scheduler-surface">
          <div className="scheduler-day-headers">
            <span className="scheduler-header-axis" aria-hidden="true" />
            {props.weekDates.map((date, index) => <div key={date}
              className={`${date === today ? 'is-today ' : ''}${index === 6 ? 'is-last' : ''}`.trim()}>
              <span>{DAY_NAMES[index]}요일</span><strong>{Number(date.slice(-2))}</strong>
              {date === today && <small>오늘</small>}
            </div>)}
          </div>
          <div className="scheduler-body-grid">
            <div className="scheduler-time-axis">
              {timeLabels().map(({ minute, label }) => <span key={minute}
                className={minute === SCHEDULER_START_MINUTES ? 'is-first' : minute === SCHEDULER_END_MINUTES ? 'is-last' : ''}
                style={{ top: minuteOffset(minute, slotHeight) }}>{label}</span>)}
            </div>
            <div className="scheduler-days">
              {props.weekDates.map((date) => <DayLane key={date} date={date} today={today} slotHeight={slotHeight}
                items={planned.filter((item) => item.plannedStartAt && seoulDateKey(item.plannedStartAt) === date)}
                preview={dropPreview?.date === date ? dropPreview : null}
                dragState={dragState}
                onDragStart={(item, event) => beginDrag(item, event, true)}
                onDragEnd={finishDrag}
                onSelect={props.onSelectItem}
                onPreview={setDropPreview}
                onDrop={(event, minutes) => {
                  const item = findDragged(event);
                  if (!item) return;
                  const duration = dragStateRef.current?.duration ?? SCHEDULER_DEFAULT_DURATION;
                  props.onUpdatePlan(item, buildPlan(date, minutes, duration));
                  finishDrag();
                }}
                onResize={(item, minutes) => {
                  if (!item.plannedStartAt) return;
                  const start = minutesFromPlannedInstant(item.plannedStartAt);
                  props.onUpdatePlan(item, buildPlan(date, start, minutes - start));
                }} />)}
              {todayLine(props.weekDates, today, slotHeight)}
            </div>
          </div>
        </div>
      </div>
    </section>
  </div>;
}

function UnplannedCard({ item, today, onSelect, onDragStart, onDragEnd }: {
  item: CalendarItem; today: string;
  onSelect(): void;
  onDragStart(event: DragEvent<HTMLElement>): void; onDragEnd(): void;
}) {
  return <button type="button" className="scheduler-unplanned-card" draggable
    aria-label={`${item.title} 상세보기`} onClick={onSelect} onDragStart={(event) => {
    useCardAsDragPreview(event, 'scheduler-unplanned-list');
    onDragStart(event);
  }} onDragEnd={onDragEnd}
    style={{ '--item-color': item.color } as CSSProperties}>
    <div><strong>{item.title}</strong><span>{item.courseName ?? '미분류•기타'}</span></div>
    <em>{ddayForItem(item, today)}</em>
  </button>;
}

function DayLane({ date, today, slotHeight, items, preview, dragState, onDrop, onPreview, onDragStart, onDragEnd,
  onSelect, onResize }: {
  date: string; today: string; slotHeight: number; items: CalendarItem[]; preview: DropPreview | null;
  dragState: SchedulerDragState | null;
  onDrop(event: DragEvent<HTMLDivElement>, minutes: number): void;
  onPreview(preview: DropPreview | null): void;
  onDragStart(item: CalendarItem, event: DragEvent<HTMLElement>): void;
  onDragEnd(): void;
  onSelect(item: CalendarItem): void;
  onResize(item: CalendarItem, endMinutes: number): void;
}) {
  const layout = layoutOverlaps(items.map((item) => ({ id: itemKey(item),
    ...plannedMinutesRange(item.plannedStartAt!, item.plannedEndAt!),
  })));
  const resizeClickSuppressed = useRef(false);
  const resizeReleaseTimer = useRef<number | null>(null);

  function beginResize() {
    if (resizeReleaseTimer.current !== null) window.clearTimeout(resizeReleaseTimer.current);
    resizeClickSuppressed.current = true;
  }

  function finishResize() {
    resizeReleaseTimer.current = window.setTimeout(() => {
      resizeClickSuppressed.current = false;
      resizeReleaseTimer.current = null;
    }, 0);
  }

  function cancelResize() {
    if (resizeReleaseTimer.current !== null) window.clearTimeout(resizeReleaseTimer.current);
    resizeReleaseTimer.current = null;
    resizeClickSuppressed.current = false;
  }

  function previewFor(event: DragEvent<HTMLDivElement>) {
    if (!dragState) return null;
    const rect = event.currentTarget.getBoundingClientRect();
    const pointerY = Number.isFinite(event.clientY) ? event.clientY : rect.top;
    const pointerMinutes = SCHEDULER_START_MINUTES
      + ((pointerY - rect.top) / slotHeight) * SCHEDULER_SLOT_MINUTES;
    const start = planStartFromPointer(pointerMinutes, dragState.grabOffsetMinutes, dragState.duration);
    return { date, start, duration: dragState.duration, color: '#7b2336' };
  }

  return <div aria-label={`${date} 시간 배치`}
    className={`scheduler-day-lane${date === today ? ' is-today' : ''}`}
    onDragOver={(event) => {
      event.preventDefault();
      event.dataTransfer.dropEffect = 'move';
      const next = previewFor(event);
      if (next && (!preview || preview.start !== next.start || preview.duration !== next.duration)) onPreview(next);
    }}
    onDragLeave={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) onPreview(null);
    }}
    onDrop={(event) => {
      event.preventDefault();
      const next = previewFor(event);
      if (next) onDrop(event, next.start);
    }}>
    {preview && <div className="scheduler-drop-preview" aria-label="배치 미리보기"
      style={{ top: minuteOffset(preview.start, slotHeight), height: preview.duration / 30 * slotHeight }} />}
    {items.map((item) => {
      const { start, end, duration } = plannedMinutesRange(item.plannedStartAt!, item.plannedEndAt!);
      const overdue = isOverdue(item, date);
      const position = layout.get(itemKey(item)) ?? { lane: 0, laneCount: 1 };
      const width = 100 / position.laneCount;
      return <div key={itemKey(item)}
        className={`scheduler-block${overdue ? ' is-overdue' : ''}${duration <= 30 ? ' is-short' : ''}`}
        title={`${item.title} · 실행 ${timeText(start)}–${timeText(end)} · 마감 ${deadlineKey(item)}`}
        role="button" tabIndex={0} aria-label={`${item.title} 상세보기`}
        onClick={(event) => {
          if (resizeClickSuppressed.current) {
            event.preventDefault();
            resizeClickSuppressed.current = false;
            return;
          }
          onSelect(item);
        }}
        onKeyDown={(event) => {
          if (event.target !== event.currentTarget || (event.key !== 'Enter' && event.key !== ' ')) return;
          event.preventDefault();
          onSelect(item);
        }}
        draggable onDragStart={(event) => onDragStart(item, event)} onDragEnd={onDragEnd}
        style={{
          '--item-color': item.color,
          top: minuteOffset(start, slotHeight), height: Math.max(slotHeight, duration / 30 * slotHeight),
          left: `calc(${position.lane * width}% + 0.2rem)`,
          width: `calc(${width}% - 0.4rem)`,
        } as CSSProperties}>
        <div className="scheduler-block-topline">
          <span>{timeText(start)}–{timeText(end)}</span><em>{ddayForItem(item, today)}</em>
        </div>
        <strong>{item.title}</strong>
        {overdue
          ? <small className="scheduler-block-warning">마감 이후 계획</small>
          : <small className="scheduler-block-course">{item.courseName ?? '미분류•기타'}</small>}
        <ResizeHandle slotHeight={slotHeight} item={item} start={start} end={end} onResize={onResize}
          onResizeStart={beginResize} onResizeEnd={finishResize} onResizeCancel={cancelResize} />
      </div>;
    })}
  </div>;
}

function ResizeHandle({ slotHeight, item, start, end, onResize, onResizeStart, onResizeEnd, onResizeCancel }: {
  slotHeight: number; item: CalendarItem; start: number; end: number; onResize(item: CalendarItem, endMinutes: number): void;
  onResizeStart(): void; onResizeEnd(): void; onResizeCancel(): void;
}) {
  function begin(event: PointerEvent<HTMLButtonElement>) {
    event.preventDefault(); event.stopPropagation();
    onResizeStart();
    const originY = Number.isFinite(event.clientY) ? event.clientY : 0;
    const block = event.currentTarget.parentElement;
    const move = (pointer: globalThis.PointerEvent) => {
      const pointerY = Number.isFinite(pointer.clientY) ? pointer.clientY : originY;
      const delta = Math.round((pointerY - originY) / slotHeight) * 30;
      block?.style.setProperty('height',
        `${Math.max(slotHeight, (Math.max(start + 30, end + delta) - start) / 30 * slotHeight)}px`);
    };
    const cleanup = () => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', finish);
      window.removeEventListener('pointercancel', cancel);
    };
    const finish = (pointer: globalThis.PointerEvent) => {
      const pointerY = Number.isFinite(pointer.clientY) ? pointer.clientY : originY;
      const delta = Math.round((pointerY - originY) / slotHeight) * 30;
      onResize(item, Math.min(SCHEDULER_END_MINUTES, Math.max(start + 30, end + delta)));
      cleanup();
      onResizeEnd();
    };
    const cancel = () => {
      cleanup();
      onResizeCancel();
    };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', finish);
    window.addEventListener('pointercancel', cancel);
  }
  return <button type="button" className="scheduler-resize-handle" aria-label={`${item.title} 길이 조절`}
    onClick={(event) => event.stopPropagation()} onPointerDown={begin}><span /></button>;
}

function itemKey(item: CalendarItem) { return `${item.type}:${item.id}`; }
function minuteOffset(minutes: number, slotHeight: number) { return (minutes - SCHEDULER_START_MINUTES) / 30 * slotHeight; }
function timeText(minutes: number) {
  if (minutes === 24 * 60) return '24:00';
  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`;
}
function timeLabels() {
  return Array.from({ length: 17 }, (_, index) => {
    const hour = 8 + index;
    const displayHour = hour === 24 ? 12 : hour > 12 ? hour - 12 : hour;
    return { minute: hour * 60, label: `${hour < 12 ? 'AM' : 'PM'} ${displayHour}` };
  });
}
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
function todayLine(weekDates: string[], today: string, slotHeight: number) {
  const dayIndex = weekDates.indexOf(today);
  if (dayIndex < 0) return null;
  const now = new Date();
  const minutes = Number(new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit',
    minute: '2-digit', hourCycle: 'h23' }).format(now).replace(':', ''));
  const hour = Math.floor(minutes / 100); const minute = minutes % 100; const value = hour * 60 + minute;
  if (value < SCHEDULER_START_MINUTES || value > SCHEDULER_END_MINUTES) return null;
  return <span className="scheduler-now-line" aria-label="현재 시각"
    style={{ top: minuteOffset(value, slotHeight), left: `${dayIndex / 7 * 100}%`, width: `${100 / 7}%` }} />;
}
