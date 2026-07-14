import { useEffect, useState, type FormEvent } from 'react';
import type { CalendarItem, TodoInput } from '../api/calendar';
import { seoulDateKey } from '../dashboard/CalendarBoard';

interface TodoEditorProps {
  item?: CalendarItem;
  selectedDate: string;
  onSave(input: TodoInput): Promise<void>;
  onDelete?(): Promise<void>;
  onClose(): void;
}

const DRAFT_KEY = 'serinder.todo-draft';

export function TodoEditor({ item, selectedDate, onSave, onDelete, onClose }: TodoEditorProps) {
  const draft = !item ? readDraft() : null;
  const [title, setTitle] = useState(item?.title ?? draft?.title ?? '');
  const [note, setNote] = useState(item?.note ?? draft?.note ?? '');
  const [dueAt, setDueAt] = useState(item ? seoulDateKey(item.startsAt) : draft?.dueAt ?? selectedDate);
  const [time, setTime] = useState(item && !item.allDay ? seoulTime(item.startsAt) : draft?.time ?? '09:00');
  const [allDay, setAllDay] = useState(item?.allDay ?? draft?.allDay ?? true);
  const [pending, setPending] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!item) sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ title, note, dueAt, time, allDay }));
  }, [item, title, note, dueAt, time, allDay]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError('');
    try {
      const dueValue = allDay ? dueAt : new Date(`${dueAt}T${time}:00+09:00`).toISOString();
      await onSave({ title, note: note || null, dueAt: dueValue, allDay });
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
    <header><h2 id="todo-editor-title">{item ? '할 일 편집' : '새 할 일'}</h2><button type="button" onClick={onClose}>닫기</button></header>
    <form onSubmit={(event) => void submit(event)}>
      <label>할 일 제목<input aria-label="할 일 제목" required value={title} onChange={(event) => setTitle(event.target.value)} /></label>
      <label>날짜<input aria-label="할 일 날짜" type="date" required value={dueAt} onChange={(event) => setDueAt(event.target.value)} /></label>
      <label className="check-label"><input type="checkbox" checked={allDay} onChange={(event) => setAllDay(event.target.checked)} />하루 종일</label>
      {!allDay && <label>시간<input aria-label="할 일 시간" type="time" required value={time} onChange={(event) => setTime(event.target.value)} /></label>}
      <label>메모<textarea aria-label="메모" maxLength={2000} value={note} onChange={(event) => setNote(event.target.value)} /></label>
      {error && <p className="form-error" role="alert">{error}</p>}
      <button className="primary-button" type="submit" disabled={pending}>{item ? '변경 저장' : '할 일 저장'}</button>
    </form>
    {item && onDelete && <div className="delete-actions">
      {!confirming ? <button type="button" onClick={() => setConfirming(true)}>할 일 삭제</button>
        : <><span>정말 삭제할까요?</span><button type="button" disabled={pending} onClick={() => void remove()}>삭제 확인</button></>}
    </div>}
  </section>;
}

interface TodoDraft extends Partial<TodoInput> { time?: string }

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
