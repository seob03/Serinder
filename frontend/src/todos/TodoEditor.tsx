import { useState, type FormEvent } from 'react';
import type { CalendarItem, Course, TodoColor, TodoInput } from '../api/calendar';
import { addDaysToDateKey, seoulDateKey } from '../dashboard/CalendarBoard';
import { ConfirmDialog } from '../dashboard/ConfirmDialog';
import { StarIcon } from '../dashboard/Icons';
import { TodoColorPalette } from './TodoColorPalette';

interface TodoEditorProps {
  item?: CalendarItem;
  selectedDate: string;
  courses?: Course[];
  palette?: TodoColor[];
  onAddColor?(label: string, color: string): Promise<void> | void;
  onUpdateColor?(id: string, label: string, color: string): Promise<void> | void;
  onDeleteColor?(id: string): Promise<void> | void;
  placement?: {
    date: string;
    plannedStartAt?: string | null;
    plannedEndAt?: string | null;
  };
  onSave(input: TodoInput, placementDate?: string): Promise<void>;
  onDelete?(): Promise<void>;
  onClose(): void;
}

export const TODO_COLORS = [
  { value: '#7B2336', label: '기본 색상 1' },
  { value: '#2563EB', label: '기본 색상 2' },
] as const;

export const DEFAULT_TODO_PALETTE: TodoColor[] = TODO_COLORS.map((entry, index) => ({
  id: `default-${index}`, label: entry.label, color: entry.value, displayOrder: index,
}));

export const DEFAULT_TODO_SUBJECT = '미분류•기타';

export function TodoEditor({
  item, selectedDate, courses = [], palette = DEFAULT_TODO_PALETTE,
  placement, onAddColor, onUpdateColor, onDeleteColor, onSave, onDelete, onClose,
}: TodoEditorProps) {
  const [title, setTitle] = useState(item?.title ?? '');
  const [subject, setSubject] = useState(
    item?.courseName === DEFAULT_TODO_SUBJECT ? '' : item?.courseName ?? '',
  );
  const initialStartDate = item ? seoulDateKey(item.originalStartsAt ?? item.startsAt) : selectedDate;
  const initialEndDate = item?.endsAt
    ? (item.allDay ? addDaysToDateKey(seoulDateKey(item.endsAt), -1) : seoulDateKey(item.endsAt))
    : initialStartDate;
  const [startDate, setStartDate] = useState(initialStartDate);
  const [endDate, setEndDate] = useState(initialEndDate);
  const [color, setColor] = useState(item?.color ?? palette[0]?.color ?? TODO_COLORS[0].value);
  const [important, setImportant] = useState(item?.important ?? false);
  const [placementDate, setPlacementDate] = useState(placement?.date ?? selectedDate);
  const [rangeOpen, setRangeOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError('');
    try {
      const dueValue = startDate;
      const endsValue = addDaysToDateKey(endDate, 1);
      if (new Date(`${endsValue}T00:00:00+09:00`).getTime()
          <= new Date(`${startDate}T00:00:00+09:00`).getTime()) {
        setError('종료 일시는 시작 일시보다 뒤여야 합니다.');
        return;
      }
      const input = {
        title, subject: subject.trim() || null, dueAt: dueValue, endsAt: endsValue, allDay: true,
        color, important, folderId: null,
      };
      if (placement) await onSave(input, placementDate);
      else await onSave(input);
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
        {item && onDelete && <button className="quiet-button todo-editor-delete" type="button"
          onClick={() => setConfirming(true)}>삭제</button>}
        <button className="quiet-button todo-editor-close" type="button"
          onClick={onClose}>{item ? '닫기' : '취소'}</button>
      </div>
    </header>
    <form onSubmit={(event) => void submit(event)}>
      {placement && <section className="todo-placement-summary" aria-label="현재 위치 변경">
        <div className="todo-placement-copy">
          <strong>현재 위치</strong>
          <span>{placementLabel(placement)}</span>
          <small>날짜를 바꾸면 기존 시간 배치는 해제되고, 선택한 날짜의 미배치 Todo로 이동해요.</small>
        </div>
        <label>이동할 날짜<input aria-label="이동할 날짜" type="date" required value={placementDate}
          onChange={(event) => setPlacementDate(event.target.value)} /></label>
      </section>}
      <label>할 일 제목<input aria-label="할 일 제목" required value={title} onChange={(event) => setTitle(event.target.value)} /></label>
      <label><span className="field-label-line">부가 설명 또는 과목명 <span className="optional-label">(선택)</span></span>
        <input aria-label="부가 설명 또는 과목명" maxLength={200} list="todo-subject-options"
          placeholder={DEFAULT_TODO_SUBJECT} value={subject}
          onChange={(event) => setSubject(event.target.value)} />
      </label>
      <datalist id="todo-subject-options">
        {[...new Set(courses.map((course) => course.name))].map((name) => <option key={name} value={name} />)}
      </datalist>
      {placement ? <section className={`todo-date-range${rangeOpen ? ' is-open' : ''}`}>
        <button type="button" className="todo-date-range-toggle" aria-expanded={rangeOpen}
          onClick={() => setRangeOpen((open) => !open)}>
          <span>일정 범위</span><span aria-hidden="true">⌄</span>
        </button>
        {rangeOpen && <><DateRange startDate={startDate} endDate={endDate}
          onStartDateChange={(value) => { setStartDate(value); if (endDate < value) setEndDate(value); }}
          onEndDateChange={setEndDate} />
          <p>여러 날에 걸친 Todo일 때만 조정하세요. 현재 위치는 Todo가 실제로 놓이는 날짜이고, 일정 범위는 캘린더에 표시되는 기간이에요.</p></>}
      </section> : <DateRange startDate={startDate} endDate={endDate}
        onStartDateChange={(value) => { setStartDate(value); if (endDate < value) setEndDate(value); }}
        onEndDateChange={setEndDate} />}
      <fieldset className="todo-palette"><legend>할 일 색상</legend>
        <TodoColorPalette palette={palette} value={color} name="todo-color" onChange={setColor}
          onAddColor={onAddColor} onUpdateColor={onUpdateColor} onDeleteColor={onDeleteColor} />
      </fieldset>
      <label className="important-toggle"><input aria-label="중요한 할 일" type="checkbox" checked={important}
        onChange={(event) => setImportant(event.target.checked)} />
        <span className="important-toggle-icon" aria-hidden="true"><StarIcon filled={important} /></span>
        <span><strong>중요 일정</strong><small>카드 모서리에 별로 표시해요.</small></span>
      </label>
      {error && <p className="form-error" role="alert">{error}</p>}
      <button className="primary-button" type="submit" disabled={pending}>{item ? '변경 저장' : '할 일 저장'}</button>
    </form>
    <ConfirmDialog open={confirming} title="할 일 삭제 확인"
      message="삭제하면 복구할 수 없습니다." pending={pending}
      onCancel={() => setConfirming(false)} onConfirm={() => void remove()} />
  </section>;
}

function DateRange({ startDate, endDate, onStartDateChange, onEndDateChange }: {
  startDate: string;
  endDate: string;
  onStartDateChange(value: string): void;
  onEndDateChange(value: string): void;
}) {
  return <div className="todo-date-grid">
    <label>시작 날짜<input aria-label="할 일 날짜" type="date" required value={startDate}
      onChange={(event) => onStartDateChange(event.target.value)} /></label>
    <label>종료 날짜<input aria-label="종료 날짜" type="date" required min={startDate} value={endDate}
      onChange={(event) => onEndDateChange(event.target.value)} /></label>
  </div>;
}

function placementLabel(placement: NonNullable<TodoEditorProps['placement']>) {
  const date = new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul', month: 'long', day: 'numeric', weekday: 'long',
  }).format(new Date(`${placement.date}T00:00:00+09:00`));
  if (!placement.plannedStartAt || !placement.plannedEndAt) return `${date} · 미배치`;
  const time = (value: string) => {
    const parts = new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul', hour: 'numeric', minute: '2-digit', hour12: true,
    }).formatToParts(new Date(value));
    return {
      period: parts.find((part) => part.type === 'dayPeriod')?.value ?? '',
      clock: `${parts.find((part) => part.type === 'hour')?.value ?? ''}:${parts.find((part) => part.type === 'minute')?.value ?? ''}`,
    };
  };
  const start = time(placement.plannedStartAt);
  const end = time(placement.plannedEndAt);
  const range = start.period === end.period
    ? `${start.period} ${start.clock}–${end.clock}`
    : `${start.period} ${start.clock}–${end.period} ${end.clock}`;
  return `${date} · ${range}`;
}
