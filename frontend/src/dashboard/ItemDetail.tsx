import { useEffect, useState } from 'react';
import type { CalendarItem, TodoColor } from '../api/calendar';
import { DEFAULT_TODO_PALETTE } from '../todos/TodoEditor';
import { TodoColorPalette } from '../todos/TodoColorPalette';
import { seoulDateKey } from './CalendarBoard';
import { deadlineLabel } from './deadline';
import { StarIcon } from './Icons';

interface ItemDetailProps {
  item: CalendarItem;
  onSaveNote(item: CalendarItem, note: string): Promise<void>;
  onToggleImportant(item: CalendarItem, important: boolean): Promise<void>;
  onChangeCourseColor?(courseId: string, color: string): Promise<void> | void;
  palette?: TodoColor[];
  onAddColor?(color: string): Promise<void> | void;
  onDeleteColor?(id: string): Promise<void> | void;
  onReorderColors?(ids: string[]): Promise<void> | void;
  onClose(): void;
}

export function ItemDetail({
  item, onSaveNote, onToggleImportant, onChangeCourseColor,
  palette = DEFAULT_TODO_PALETTE, onAddColor, onDeleteColor, onReorderColors, onClose,
}: ItemDetailProps) {
  const [note, setNote] = useState(item.note ?? '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => setNote(item.note ?? ''), [item.id]);
  async function save() {
    setSaving(true);
    setError('');
    try { await onSaveNote(item, note); }
    catch { setError('메모를 저장하지 못했습니다. 다시 시도해 주세요.'); }
    finally { setSaving(false); }
  }
  async function toggleImportant(important: boolean) {
    setError('');
    try { await onToggleImportant(item, important); }
    catch { setError('중요 상태를 저장하지 못했습니다. 다시 시도해 주세요.'); }
  }
  const originalStart = item.originalStartsAt ?? item.startsAt;
  const deadline = deadlineLabel(item.endsAt, seoulDateKey(new Date().toISOString()), item.allDay);
  return <section className="item-detail" aria-labelledby="item-detail-title">
    <header><h2 id="item-detail-title">가져온 일정 상세</h2>
      <button className="quiet-button todo-editor-close" type="button" onClick={onClose}>닫기</button></header>
    <label className="readonly-field">일정 제목 <span className="readonly-hint">수정 불가</span>
      <input aria-label="일정 제목" value={item.title} disabled /></label>
    <dl className="item-date-summary">
      <div><dt>시작</dt><dd>{formatDateTime(originalStart, item.allDay)}</dd></div>
      <div><dt>마감</dt><dd>{item.endsAt ? formatDeadline(item.endsAt, item.allDay) : '마감 없음'}</dd></div>
      {deadline && <div><dt>상태</dt><dd className="deadline-status">{deadline}
        {deadline.startsWith('마감까지') && <span> (오늘 기준)</span>}</dd></div>}
    </dl>
    <label className="readonly-field">강좌 <span className="readonly-hint">수정 불가</span>
      <input aria-label="강좌" value={item.courseName ?? ''} disabled /></label>
    {item.courseId && <fieldset className="todo-palette course-detail-palette">
      <legend>강좌 색상</legend>
      <TodoColorPalette palette={palette} value={item.color} name={`detail-course-color-${item.courseId}`}
        onChange={(color) => void onChangeCourseColor?.(item.courseId!, color)}
        onAddColor={onAddColor} onDeleteColor={onDeleteColor} onReorderColors={onReorderColors} />
    </fieldset>}
    <label className="important-toggle"><input aria-label="중요 일정" type="checkbox" checked={item.important}
      onChange={(event) => void toggleImportant(event.target.checked)} />
      <span className="important-toggle-icon" aria-hidden="true"><StarIcon filled={item.important} /></span>
      <span><strong>중요 일정</strong><small>카드 모서리에 별로 표시해요.</small></span>
    </label>
    <label>메모<textarea aria-label="메모" value={note} onChange={(event) => setNote(event.target.value)} maxLength={2000} /></label>
    {error && <p className="form-error" role="alert">{error}</p>}
    <button className="primary-button" type="button" disabled={saving} onClick={() => void save()}>메모 저장</button>
  </section>;
}

function formatDateTime(value: string, allDay: boolean) {
  const date = seoulDateKey(value).slice(5).replace('-', '/');
  if (allDay) return date;
  return `${date} ${new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).format(new Date(value))}`;
}

function formatDeadline(value: string, allDay: boolean) {
  if (!allDay) return formatDateTime(value, false);
  return seoulDateKey(new Date(new Date(value).getTime() - 1).toISOString()).slice(5).replace('-', '/');
}
