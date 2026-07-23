import { useState, type FormEvent } from 'react';
import type { RecurringSchedule, RecurringScheduleInput } from '../api/calendar';
import { TODO_COLORS } from '../todos/TodoEditor';

interface RecurringSchedulesProps {
  schedules: RecurringSchedule[];
  onCreate(input: RecurringScheduleInput): Promise<void> | void;
  onUpdate(id: string, input: RecurringScheduleInput): Promise<void> | void;
  onDelete(id: string): Promise<void> | void;
}

const EXPANDED_KEY = 'serinder.recurring-schedules-expanded';

export function RecurringSchedules({ schedules, onCreate, onUpdate, onDelete }: RecurringSchedulesProps) {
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
        <span aria-hidden="true">{expanded ? '▾' : '▸'}</span>
        <h2 id="recurring-schedules-title">반복 일정</h2>
        {schedules.length > 0 && <span className="recurring-count">{schedules.length}</span>}
      </button>
      {expanded && <button type="button" aria-label="새 반복 일정" onClick={() => setEditing('new')}>＋</button>}
    </div>
    {expanded && <>
      {schedules.length === 0 && <p className="empty-folder">매주 올라오는 강의를 미리 등록해 보세요.</p>}
      <ul className="recurring-list">
        {schedules.map((schedule) => <li key={schedule.id}>
          <span className="recurring-color" style={{ '--item-color': schedule.color } as React.CSSProperties} />
          <button type="button" aria-label={`${schedule.baseTitle} 반복 일정 편집`} onClick={() => setEditing(schedule)}>
            <strong>{schedule.baseTitle}</strong>
            <small>{schedule.intervalWeeks}주마다 · {schedule.firstDate}부터</small>
          </button>
          <button type="button" aria-label={`${schedule.baseTitle} 반복 일정 삭제`}
            onClick={() => setConfirmDelete(schedule.id)}>×</button>
          {confirmDelete === schedule.id && <div className="recurring-delete-confirm">
            <span>이후의 미수정 회차도 삭제할까요?</span>
            <button type="button" aria-label="삭제 확인" onClick={async () => {
              await onDelete(schedule.id); setConfirmDelete(null);
            }}>삭제</button>
            <button type="button" onClick={() => setConfirmDelete(null)}>취소</button>
          </div>}
        </li>)}
      </ul>
    </>}
    {editing && <RecurringScheduleForm schedule={editing === 'new' ? undefined : editing}
      onCancel={() => setEditing(null)}
      onSubmit={async (input) => {
        if (editing === 'new') await onCreate(input);
        else await onUpdate(editing.id, input);
        setEditing(null);
      }} />}
  </section>;
}

function RecurringScheduleForm({
  schedule, onSubmit, onCancel,
}: {
  schedule?: RecurringSchedule;
  onSubmit(input: RecurringScheduleInput): Promise<void> | void;
  onCancel(): void;
}) {
  const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Seoul' });
  const [baseTitle, setBaseTitle] = useState(schedule?.baseTitle ?? '');
  const [firstDate, setFirstDate] = useState(schedule?.firstDate ?? today);
  const [intervalWeeks, setIntervalWeeks] = useState(schedule?.intervalWeeks ?? 1);
  const [repeatUntil, setRepeatUntil] = useState(schedule?.repeatUntil ?? today);
  const [deadlineMode, setDeadlineMode] = useState<RecurringScheduleInput['deadlineMode']>(
    schedule?.deadlineMode ?? 'RELATIVE',
  );
  const [fixedDeadline, setFixedDeadline] = useState(schedule?.fixedDeadline ?? today);
  const [relativeAmount, setRelativeAmount] = useState(schedule?.relativeAmount ?? 1);
  const [relativeUnit, setRelativeUnit] = useState<'DAY' | 'WEEK'>(schedule?.relativeUnit ?? 'WEEK');
  const [color, setColor] = useState(schedule?.color ?? TODO_COLORS[0].value);
  const [important, setImportant] = useState(schedule?.important ?? false);
  const [note, setNote] = useState(schedule?.note ?? '');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError('');
    if (repeatUntil < firstDate) {
      setError('반복 종료 날짜는 첫 시작 날짜보다 빠를 수 없습니다.');
      return;
    }
    if (deadlineMode === 'FIXED_DATE' && fixedDeadline < repeatUntil) {
      setError('고정 마감은 마지막 회차 시작일보다 빠를 수 없습니다.');
      return;
    }
    setPending(true);
    try {
      await onSubmit({
        baseTitle, firstDate, intervalWeeks, repeatUntil, deadlineMode,
        fixedDeadline: deadlineMode === 'FIXED_DATE' ? fixedDeadline : null,
        relativeAmount: deadlineMode === 'RELATIVE' ? relativeAmount : null,
        relativeUnit: deadlineMode === 'RELATIVE' ? relativeUnit : null,
        color, important, note: note || null,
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
        <button type="button" aria-label="반복 일정 닫기" onClick={onCancel}>×</button></header>
      <label>일정 이름<input aria-label="반복 일정 이름" required maxLength={200}
        value={baseTitle} onChange={(event) => setBaseTitle(event.target.value)} /></label>
      <div className="recurring-date-grid">
        <label>첫 시작 날짜<input aria-label="첫 시작 날짜" type="date" required value={firstDate}
          onChange={(event) => {
            setFirstDate(event.target.value);
            if (repeatUntil < event.target.value) setRepeatUntil(event.target.value);
          }} /></label>
        <label>반복 종료 날짜<input aria-label="반복 종료 날짜" type="date" required min={firstDate}
          value={repeatUntil} onChange={(event) => setRepeatUntil(event.target.value)} /></label>
      </div>
      <label>반복 주기<div className="recurring-interval">
        <input aria-label="반복 주기" type="number" min="1" max="52" required value={intervalWeeks}
          onChange={(event) => setIntervalWeeks(Number(event.target.value))} /><span>주마다</span>
      </div></label>
      <fieldset className="recurring-deadline-mode"><legend>마감 방식</legend>
        <label><input type="radio" name="deadline-mode" checked={deadlineMode === 'RELATIVE'}
          onChange={() => setDeadlineMode('RELATIVE')} />회차마다</label>
        <label><input type="radio" name="deadline-mode" checked={deadlineMode === 'FIXED_DATE'}
          onChange={() => setDeadlineMode('FIXED_DATE')} />고정 날짜</label>
      </fieldset>
      {deadlineMode === 'RELATIVE' ? <div className="recurring-relative">
        <span>각 시작일로부터</span>
        <input aria-label="상대 마감 값" type="number" min="1" required value={relativeAmount}
          onChange={(event) => setRelativeAmount(Number(event.target.value))} />
        <select aria-label="상대 마감 단위" value={relativeUnit}
          onChange={(event) => setRelativeUnit(event.target.value as 'DAY' | 'WEEK')}>
          <option value="DAY">일 뒤</option><option value="WEEK">주 뒤</option>
        </select>
      </div> : <label>고정 마감 날짜<input aria-label="고정 마감 날짜" type="date" required min={repeatUntil}
        value={fixedDeadline} onChange={(event) => setFixedDeadline(event.target.value)} /></label>}
      <fieldset className="todo-palette recurring-palette"><legend>색상</legend>
        {TODO_COLORS.map((option) => <label key={option.value} title={option.label}>
          <input type="radio" name="recurring-color" aria-label={`반복 일정 ${option.label}`}
            checked={color === option.value} onChange={() => setColor(option.value)} />
          <span style={{ '--todo-color': option.value } as React.CSSProperties} />
        </label>)}
      </fieldset>
      <label className="check-label"><input type="checkbox" checked={important}
        onChange={(event) => setImportant(event.target.checked)} />중요 일정</label>
      <label>메모<textarea aria-label="반복 일정 메모" maxLength={2000} value={note}
        onChange={(event) => setNote(event.target.value)} /></label>
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="recurring-form-actions">
        <button type="button" onClick={onCancel}>취소</button>
        <button className="primary-button" type="submit" aria-label="반복 일정 저장" disabled={pending}>
          {pending ? '저장 중…' : '저장'}
        </button>
      </div>
    </form>
  </div>;
}
