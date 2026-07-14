import { useEffect, useState } from 'react';
import type { CalendarItem } from '../api/calendar';
import { seoulDateKey } from './CalendarBoard';

interface ItemDetailProps {
  item: CalendarItem;
  onSaveNote(item: CalendarItem, note: string): Promise<void>;
  onClose(): void;
}

export function ItemDetail({ item, onSaveNote, onClose }: ItemDetailProps) {
  const [note, setNote] = useState(item.note ?? '');
  const [saving, setSaving] = useState(false);
  useEffect(() => setNote(item.note ?? ''), [item]);
  async function save() {
    setSaving(true);
    try { await onSaveNote(item, note); } finally { setSaving(false); }
  }
  return <section className="item-detail" aria-labelledby="item-detail-title">
    <header><h2 id="item-detail-title">가져온 일정 상세</h2><button type="button" onClick={onClose}>닫기</button></header>
    <label>일정 제목<input aria-label="일정 제목" value={item.title} disabled /></label>
    <label>일정 날짜<input aria-label="일정 날짜" value={seoulDateKey(item.startsAt)} disabled /></label>
    <label>강좌<input value={item.courseName ?? ''} disabled /></label>
    <label>메모<textarea aria-label="메모" value={note} onChange={(event) => setNote(event.target.value)} maxLength={2000} /></label>
    <button className="primary-button" type="button" disabled={saving} onClick={() => void save()}>메모 저장</button>
  </section>;
}
