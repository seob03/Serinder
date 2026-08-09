import { useState, type FormEvent } from 'react';
import { createPortal } from 'react-dom';
import type { RecurringSchedule, RecurringScheduleInput, TodoColor } from '../api/calendar';
import { DEFAULT_TODO_PALETTE, TODO_COLORS } from '../todos/TodoEditor';
import { TodoColorPalette } from '../todos/TodoColorPalette';
import { ChevronIcon, CloseIcon, RepeatIcon, StarIcon, TrashIcon } from './Icons';

interface RecurringSchedulesProps {
  schedules: RecurringSchedule[];
  onCreate(input: RecurringScheduleInput): Promise<void> | void;
  onUpdate(id: string, input: RecurringScheduleInput): Promise<void> | void;
  onDelete(id: string): Promise<void> | void;
  palette?: TodoColor[];
  onAddColor?(label: string, color: string): Promise<void> | void;
  onUpdateColor?(id: string, label: string, color: string): Promise<void> | void;
  onDeleteColor?(id: string): Promise<void> | void;
}

const EXPANDED_KEY = 'serinder.recurring-schedules-expanded';
const WEEKDAYS: Array<{ value: RecurringScheduleInput['weekday']; label: string; aria: string }> = [
  { value: 'SUNDAY', label: '일', aria: '일요일' },
  { value: 'MONDAY', label: '월', aria: '월요일' },
  { value: 'TUESDAY', label: '화', aria: '화요일' },
  { value: 'WEDNESDAY', label: '수', aria: '수요일' },
  { value: 'THURSDAY', label: '목', aria: '목요일' },
  { value: 'FRIDAY', label: '금', aria: '금요일' },
  { value: 'SATURDAY', label: '토', aria: '토요일' },
];
const WEEKDAY_INDEX = Object.fromEntries(WEEKDAYS.map((day, index) => [day.value, index])) as
  Record<RecurringScheduleInput['weekday'], number>;

function lastOccurrenceDate(start: string, end: string, weekday: RecurringScheduleInput['weekday']) {
  const startDate = new Date(`${start}T00:00:00Z`);
  const firstOffset = (WEEKDAY_INDEX[weekday] - startDate.getUTCDay() + 7) % 7;
  const first = new Date(startDate);
  first.setUTCDate(first.getUTCDate() + firstOffset);
  const endDate = new Date(`${end}T00:00:00Z`);
  if (first > endDate) return null;
  const elapsedDays = Math.floor((endDate.getTime() - first.getTime()) / 86_400_000);
  const last = new Date(first);
  last.setUTCDate(first.getUTCDate() + Math.floor(elapsedDays / 7) * 7);
  return last.toISOString().slice(0, 10);
}

export function RecurringSchedules({
  schedules, onCreate, onUpdate, onDelete, palette = DEFAULT_TODO_PALETTE,
  onAddColor, onUpdateColor, onDeleteColor,
}: RecurringSchedulesProps) {
  const [expanded, setExpanded] = useState(() => localStorage.getItem(EXPANDED_KEY) === 'true');
  const [editing, setEditing] = useState<RecurringSchedule | 'new' | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);

  function toggle() {
    const next = !expanded;
    setExpanded(next);
    localStorage.setItem(EXPANDED_KEY, String(next));
  }

  return <section className="recurring-schedules" aria-labelledby="recurring-schedules-title">
    <div className="sidebar-section-title">
      <button className="recurring-section-toggle" type="button" onClick={toggle}
        aria-expanded={expanded} aria-label={`반복 일정 ${expanded ? '접기' : '펼치기'}`}>
        <RepeatIcon />
        <h2 id="recurring-schedules-title">반복 일정</h2>
        <ChevronIcon direction={expanded ? 'down' : 'right'} />
      </button>
    </div>
    {expanded && <>
      {schedules.length === 0 && <p className="recurring-helper">매주 올라오는 강의를 미리 등록해 보세요.</p>}
      <ul className="recurring-list">
        {schedules.map((schedule) => <li className="today-item recurring-card" key={schedule.id}
          aria-label={`${schedule.baseTitle} 반복 일정`}
          style={{ '--item-color': schedule.color } as React.CSSProperties}>
          <button type="button" aria-label={`${schedule.baseTitle} 반복 일정 편집`} onClick={() => setEditing(schedule)}>
            <strong title={schedule.baseTitle}>{schedule.baseTitle}</strong>
            <small>매주 {WEEKDAYS.find((day) => day.value === schedule.weekday)?.label}요일</small>
          </button>
          <button type="button" aria-label={`${schedule.baseTitle} 반복 일정 삭제`} title="반복 일정 삭제"
            onClick={() => setConfirmDelete(schedule.id)}><TrashIcon /></button>
          {confirmDelete === schedule.id && <div className="recurring-delete-confirm">
          <span>이 반복 일정의 모든 회차를 삭제할까요?</span>
            <button type="button" aria-label="삭제 확인" onClick={async () => {
              await onDelete(schedule.id); setConfirmDelete(null);
            }}>삭제</button>
            <button type="button" onClick={() => setConfirmDelete(null)}>취소</button>
          </div>}
        </li>)}
        <li className="recurring-add-card-wrap">
          <button className="library-add-card recurring-add-card" type="button" aria-label="반복 일정 추가하기"
            onClick={() => setEditing('new')}>
            <span aria-hidden="true">＋</span>
            <span>반복 일정 추가하기</span>
          </button>
        </li>
      </ul>
    </>}
    {editing && createPortal(<RecurringScheduleForm schedule={editing === 'new' ? undefined : editing}
      palette={palette} onAddColor={onAddColor} onUpdateColor={onUpdateColor} onDeleteColor={onDeleteColor}
      onCancel={() => setEditing(null)}
      onSubmit={async (input) => {
        if (editing === 'new') await onCreate(input);
        else await onUpdate(editing.id, input);
        setEditing(null);
      }} />, document.body)}
  </section>;
}

function RecurringScheduleForm({
  schedule, palette, onAddColor, onUpdateColor, onDeleteColor, onSubmit, onCancel,
}: {
  schedule?: RecurringSchedule;
  palette: TodoColor[];
  onAddColor?(label: string, color: string): Promise<void> | void;
  onUpdateColor?(id: string, label: string, color: string): Promise<void> | void;
  onDeleteColor?(id: string): Promise<void> | void;
  onSubmit(input: RecurringScheduleInput): Promise<void> | void;
  onCancel(): void;
}) {
  const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Seoul' });
  const [baseTitle, setBaseTitle] = useState(schedule?.baseTitle ?? '');
  const [registrationStartDate, setRegistrationStartDate] = useState(schedule?.registrationStartDate ?? today);
  const [registrationEndDate, setRegistrationEndDate] = useState(schedule?.registrationEndDate ?? today);
  const [weekday, setWeekday] = useState<RecurringScheduleInput['weekday']>(
    schedule?.weekday ?? WEEKDAYS[new Date(`${today}T00:00:00+09:00`).getDay()].value,
  );
  const [deadlineMode, setDeadlineMode] = useState<RecurringScheduleInput['deadlineMode']>(
    schedule?.deadlineMode ?? 'RELATIVE',
  );
  const [fixedDeadline, setFixedDeadline] = useState(schedule?.fixedDeadline ?? today);
  const [relativeAmount, setRelativeAmount] = useState(schedule?.relativeAmount ?? 1);
  const [color, setColor] = useState(schedule?.color ?? TODO_COLORS[0].value);
  const [important, setImportant] = useState(schedule?.important ?? false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const lastOccurrence = lastOccurrenceDate(registrationStartDate, registrationEndDate, weekday);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError('');
    if (registrationEndDate < registrationStartDate) {
      setError('등록 종료 날짜는 시작 날짜보다 빠를 수 없습니다.');
      return;
    }
    if (!lastOccurrence) {
      setError('선택한 기간 안에 반복할 요일이 없습니다.');
      return;
    }
    if (deadlineMode === 'FIXED_DATE' && fixedDeadline < lastOccurrence) {
      setError('고정 마감은 마지막 회차 시작일보다 빠를 수 없습니다.');
      return;
    }
    setPending(true);
    try {
      await onSubmit({
        baseTitle, registrationStartDate, registrationEndDate, weekday, deadlineMode,
        fixedDeadline: deadlineMode === 'FIXED_DATE' ? fixedDeadline : null,
        relativeAmount: deadlineMode === 'RELATIVE' ? relativeAmount : null,
        color, important,
      });
    } catch {
      setError('반복 일정을 저장하지 못했습니다.');
    } finally {
      setPending(false);
    }
  }

  return <div className="recurring-form-backdrop" role="presentation">
    <form className="recurring-form" aria-label="반복 일정 편집" onSubmit={(event) => void submit(event)}>
      <header><div><small>RECURRING PLAN</small><h3>{schedule ? '반복 일정 편집' : '새 반복 일정'}</h3></div>
        <button className="icon-button" type="button" aria-label="반복 일정 닫기"
          onClick={onCancel}><CloseIcon /></button></header>
      <label>일정 이름<input aria-label="반복 일정 이름" required maxLength={200}
        value={baseTitle} onChange={(event) => setBaseTitle(event.target.value)} /></label>
      <div className="recurring-date-grid">
        <label>언제부터 등록할까요?<input aria-label="언제부터 등록할까요?" type="date" required value={registrationStartDate}
          onChange={(event) => {
            setRegistrationStartDate(event.target.value);
            if (registrationEndDate < event.target.value) setRegistrationEndDate(event.target.value);
          }} /></label>
        <label>언제까지 등록할까요?<input aria-label="언제까지 등록할까요?" type="date" required min={registrationStartDate}
          value={registrationEndDate} onChange={(event) => setRegistrationEndDate(event.target.value)} /></label>
      </div>
      <fieldset className="recurring-weekdays"><legend>반복할 요일 <small>매주 1회</small></legend>
        {WEEKDAYS.map((day) => <label key={day.value}>
          <input type="radio" name="recurring-weekday" aria-label={day.aria}
            checked={weekday === day.value} onChange={() => setWeekday(day.value)} />
          <span>{day.label}</span>
        </label>)}
      </fieldset>
      <fieldset className="recurring-deadline-mode"><legend>마감 방식</legend>
        <label><input type="radio" name="deadline-mode" checked={deadlineMode === 'SAME_DAY'}
          onChange={() => setDeadlineMode('SAME_DAY')} />당일</label>
        <label><input type="radio" name="deadline-mode" checked={deadlineMode === 'RELATIVE'}
          onChange={() => setDeadlineMode('RELATIVE')} />회차마다</label>
        <label><input type="radio" name="deadline-mode" checked={deadlineMode === 'FIXED_DATE'}
          onChange={() => setDeadlineMode('FIXED_DATE')} />고정 날짜</label>
      </fieldset>
      {deadlineMode === 'RELATIVE' ? <div className="recurring-relative">
        <span>각 시작일로부터</span>
        <input aria-label="상대 마감 값" type="number" min="1" max="30" required value={relativeAmount}
          onChange={(event) => setRelativeAmount(Number(event.target.value))} />
        <span>일 뒤</span>
      </div> : deadlineMode === 'FIXED_DATE' ? <label>고정 마감 날짜<input aria-label="고정 마감 날짜"
        type="date" required min={lastOccurrence ?? registrationStartDate} value={fixedDeadline}
        onChange={(event) => setFixedDeadline(event.target.value)} /></label> : null}
      <fieldset className="todo-palette recurring-palette"><legend>색상</legend>
        <TodoColorPalette palette={palette} value={color} name="recurring-color" onChange={setColor}
          onAddColor={onAddColor} onUpdateColor={onUpdateColor} onDeleteColor={onDeleteColor} />
      </fieldset>
      <label className="important-toggle"><input type="checkbox" checked={important}
        onChange={(event) => setImportant(event.target.checked)} />
        <span className="important-toggle-icon" aria-hidden="true"><StarIcon filled={important} /></span>
        <span><strong>중요 일정</strong><small>카드 모서리에 별로 표시해요.</small></span>
      </label>
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="recurring-form-actions">
        <button className="quiet-button" type="button" onClick={onCancel}>취소</button>
        <button className="primary-button" type="submit" aria-label="반복 일정 저장" disabled={pending}>
          {pending ? '저장 중…' : '저장'}
        </button>
      </div>
    </form>
  </div>;
}
