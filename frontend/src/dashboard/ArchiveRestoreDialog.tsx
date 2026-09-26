import { useEffect, useState, type FormEvent } from 'react';
import { createPortal } from 'react-dom';
import type { CalendarItem } from '../api/calendar';

interface ArchiveRestoreDialogProps {
  item: CalendarItem;
  initialDate: string;
  onCancel(): void;
  onConfirm(date: string): Promise<void> | void;
}

export function ArchiveRestoreDialog({ item, initialDate, onCancel, onConfirm }: ArchiveRestoreDialogProps) {
  const [date, setDate] = useState(initialDate);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape' && !pending) onCancel(); };
    document.addEventListener('keydown', close);
    return () => document.removeEventListener('keydown', close);
  }, [onCancel, pending]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!date || pending) return;
    setPending(true);
    setError('');
    try { await onConfirm(date); } catch { setError('보관 해제에 실패했습니다. 다시 시도해 주세요.'); }
    finally { setPending(false); }
  }

  return createPortal(<div className="archive-restore-backdrop" role="presentation"
    onMouseDown={(event) => { if (event.target === event.currentTarget && !pending) onCancel(); }}>
    <form className="archive-restore-dialog" role="dialog" aria-modal="true"
      aria-label="보관 해제 날짜 선택" onSubmit={submit}>
      <p className="archive-restore-eyebrow">RESTORE TODO</p>
      <h2>보관 해제</h2>
      <p><strong>{item.title}</strong>을 어느 날짜로 옮길까요?</p>
      <label>배치 날짜<input autoFocus type="date" value={date} required
        onChange={(event) => setDate(event.target.value)} /></label>
      {error && <p className="archive-restore-error" role="alert">{error}</p>}
      <div className="archive-restore-actions">
        <button type="button" onClick={onCancel} disabled={pending}>취소</button>
        <button type="submit" disabled={pending || !date}>{pending ? '이동 중…' : '이 날짜로 이동'}</button>
      </div>
    </form>
  </div>, document.body);
}
