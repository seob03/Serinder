import { useEffect, useState, type FormEvent } from 'react';
import type { CalendarItem, Course, TodoInput } from '../api/calendar';
import { addDaysToDateKey, seoulDateKey } from '../dashboard/CalendarBoard';

interface TodoEditorProps {
  item?: CalendarItem;
  selectedDate: string;
  courses?: Course[];
  onSave(input: TodoInput): Promise<void>;
  onDelete?(): Promise<void>;
  onClose(): void;
}

const DRAFT_KEY = 'serinder.todo-draft';

export const TODO_COLORS = [
  { value: '#2563EB', label: '파란색' },
  { value: '#7C3AED', label: '보라색' },
  { value: '#DB2777', label: '분홍색' },
  { value: '#DC2626', label: '빨간색' },
  { value: '#EA580C', label: '주황색' },
  { value: '#CA8A04', label: '노란색' },
  { value: '#16A34A', label: '초록색' },
  { value: '#0891B2', label: '청록색' },
] as const;

export const DEFAULT_TODO_SUBJECT = '미분류•기타';

export function TodoEditor({
  item, selectedDate, courses = [], onSave, onDelete, onClose,
}: TodoEditorProps) {
  const draft = !item ? readDraft() : null;
  const [title, setTitle] = useState(item?.title ?? draft?.title ?? '');
  const [subject, setSubject] = useState(
    item?.courseName === DEFAULT_TODO_SUBJECT ? '' : item?.courseName ?? draft?.subject ?? '',
  );
  const [note, setNote] = useState(item?.note ?? draft?.note ?? '');
  const initialStartDate = item ? seoulDateKey(item.startsAt) : draft?.startDate ?? draft?.dueAt ?? selectedDate;
  const initialEndDate = item?.endsAt
    ? (item.allDay ? addDaysToDateKey(seoulDateKey(item.endsAt), -1) : seoulDateKey(item.endsAt))
    : draft?.endDate ?? initialStartDate;
  const [startDate, setStartDate] = useState(initialStartDate);
  const [endDate, setEndDate] = useState(initialEndDate);
  const [startTime, setStartTime] = useState(item && !item.allDay ? seoulTime(item.startsAt) : draft?.startTime ?? draft?.time ?? '09:00');
  const [endTime, setEndTime] = useState(item && !item.allDay
    ? (item.endsAt ? seoulTime(item.endsAt) : addMinutes(seoulTime(item.startsAt), 60))
    : draft?.endTime ?? '10:00');
  const [allDay, setAllDay] = useState(item?.allDay ?? draft?.allDay ?? true);
  const [color, setColor] = useState(item?.color ?? draft?.color ?? TODO_COLORS[0].value);
  const [important, setImportant] = useState(item?.important ?? draft?.important ?? false);
  const [pending, setPending] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!item) sessionStorage.setItem(DRAFT_KEY, JSON.stringify({
      title, subject, note, startDate, endDate, startTime, endTime, allDay, color, important,
    }));
  }, [allDay, color, endDate, endTime, important, item, note, startDate, startTime, subject, title]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError('');
    try {
      const dueValue = allDay ? startDate : new Date(`${startDate}T${startTime}:00+09:00`).toISOString();
      const endsValue = allDay
        ? addDaysToDateKey(endDate, 1)
        : new Date(`${endDate}T${endTime}:00+09:00`).toISOString();
      if (new Date(endsValue).getTime() <= new Date(allDay ? `${startDate}T00:00:00+09:00` : dueValue).getTime()) {
        setError('종료 일시는 시작 일시보다 뒤여야 합니다.');
        return;
      }
      await onSave({
        title, subject: subject.trim() || null, note: note || null, dueAt: dueValue, endsAt: endsValue, allDay,
        color, important, folderId: null,
      });
      if (!item) sessionStorage.removeItem(DRAFT_KEY);
    } catch {
      setError('할 일을 저장하지 못했습니다. 로그인 후 다시 시도해 주세요.');
    } finally { setPending(false); }
  }

  async function remove() {
    if (!onDelete) return;
    setPending(true);
    try { await onDelete(); } catch { setError('할 일을 삭제하지 못했습니다.'); setPending(false); }
  }

  return <section className="todo-editor" aria-labelledby="todo-editor-title">
    <header><h2 id="todo-editor-title">{item ? '할 일 편집' : '새 할 일'}</h2>
      <div className="todo-editor-header-actions">
        {item && onDelete && (!confirming
          ? <button className="quiet-button todo-editor-delete" type="button"
            onClick={() => setConfirming(true)}>삭제</button>
          : <button className="danger-button todo-editor-delete-confirm" type="button"
            disabled={pending} onClick={() => void remove()}>삭제 확인</button>)}
        <button className="quiet-button todo-editor-close" type="button"
          onClick={onClose}>{item ? '닫기' : '취소'}</button>
      </div>
    </header>
    <form onSubmit={(event) => void submit(event)}>
      <label>할 일 제목<input aria-label="할 일 제목" required value={title} onChange={(event) => setTitle(event.target.value)} /></label>
      <label>부가 설명 또는 과목명 (선택)
        <input aria-label="부가 설명 또는 과목명" maxLength={200} list="todo-subject-options"
          placeholder={DEFAULT_TODO_SUBJECT} value={subject}
          onChange={(event) => setSubject(event.target.value)} />
      </label>
      <datalist id="todo-subject-options">
        {[...new Set(courses.map((course) => course.name))].map((name) => <option key={name} value={name} />)}
      </datalist>
      <div className="todo-date-grid">
        <label>시작 날짜<input aria-label="할 일 날짜" type="date" required value={startDate}
          onChange={(event) => { setStartDate(event.target.value); if (endDate < event.target.value) setEndDate(event.target.value); }} /></label>
        <label>종료 날짜<input aria-label="종료 날짜" type="date" required min={startDate} value={endDate}
          onChange={(event) => setEndDate(event.target.value)} /></label>
      </div>
      <label className="check-label"><input type="checkbox" checked={allDay} onChange={(event) => setAllDay(event.target.checked)} />하루 종일</label>
      {!allDay && <div className="todo-date-grid">
        <label>시작 시간<input aria-label="시작 시간" type="time" required value={startTime} onChange={(event) => setStartTime(event.target.value)} /></label>
        <label>종료 시간<input aria-label="종료 시간" type="time" required value={endTime} onChange={(event) => setEndTime(event.target.value)} /></label>
      </div>}
      <fieldset className="todo-palette"><legend>할 일 색상</legend>
        {TODO_COLORS.map((option) => <label key={option.value} title={option.label}>
          <input type="radio" name="todo-color" aria-label={option.label} value={option.value}
            checked={color === option.value} onChange={() => setColor(option.value)} />
          <span style={{ '--todo-color': option.value } as React.CSSProperties} />
        </label>)}
      </fieldset>
      <label className="check-label"><input aria-label="중요한 할 일" type="checkbox" checked={important}
        onChange={(event) => setImportant(event.target.checked)} />중요</label>
      <label>메모<textarea aria-label="메모" maxLength={2000} value={note} onChange={(event) => setNote(event.target.value)} /></label>
      {error && <p className="form-error" role="alert">{error}</p>}
      <button className="primary-button" type="submit" disabled={pending}>{item ? '변경 저장' : '할 일 저장'}</button>
    </form>
  </section>;
}

interface TodoDraft extends Partial<TodoInput> {
  time?: string;
  startDate?: string;
  endDate?: string;
  startTime?: string;
  endTime?: string;
}

function readDraft(): TodoDraft | null {
  try { return JSON.parse(sessionStorage.getItem(DRAFT_KEY) ?? 'null') as TodoDraft | null; }
  catch { return null; }
}

function seoulTime(value: string) {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(new Date(value));
  const part = (type: string) => parts.find((entry) => entry.type === type)?.value ?? '00';
  return `${part('hour')}:${part('minute')}`;
}

function addMinutes(value: string, minutes: number) {
  const [hour, minute] = value.split(':').map(Number);
  const total = hour * 60 + minute + minutes;
  return `${String(Math.floor(total / 60) % 24).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`;
}
