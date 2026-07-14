import { useEffect, useId, useRef, useState, type DragEvent, type KeyboardEvent } from 'react';
import { uploadCalendar, type ImportResult as ImportResultData } from '../api/calendar';
import { ApiRequestError } from '../api/client';
import { ImportResult } from './ImportResult';

type ImportState = 'idle' | 'ready' | 'uploading' | 'success' | 'error';

interface ImportDialogProps {
  open: boolean;
  onClose(): void;
  onImported(): void;
}

const MAX_FILE_SIZE = 5 * 1024 * 1024;

export function ImportDialog({ open, onClose, onImported }: ImportDialogProps) {
  const titleId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const [state, setState] = useState<ImportState>('idle');
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState('');
  const [result, setResult] = useState<ImportResultData | null>(null);

  useEffect(() => {
    if (!open) return;
    setState('idle');
    setFile(null);
    setError('');
    setResult(null);
    queueMicrotask(() => closeRef.current?.focus());
  }, [open]);

  if (!open) return null;

  function chooseFile(candidate?: File) {
    setError('');
    setResult(null);
    if (!candidate) return;
    if (!candidate.name.toLowerCase().endsWith('.ics')) {
      setFile(null);
      setState('error');
      setError('ICS 파일만 선택할 수 있습니다.');
      return;
    }
    if (candidate.size > MAX_FILE_SIZE) {
      setFile(null);
      setState('error');
      setError('ICS 파일은 5MB 이하만 선택할 수 있습니다.');
      return;
    }
    setFile(candidate);
    setState('ready');
  }

  function drop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    chooseFile(event.dataTransfer.files[0]);
  }

  async function submit() {
    if (!file) return;
    setState('uploading');
    setError('');
    try {
      const imported = await uploadCalendar(file);
      setResult(imported);
      setState('success');
      onImported();
    } catch (cause) {
      setState('error');
      setError(cause instanceof ApiRequestError
        ? cause.error.message
        : '일정을 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.');
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
      onClose();
      return;
    }
    if (event.key !== 'Tab') return;
    const focusable = Array.from(event.currentTarget.querySelectorAll<HTMLElement>(
      'button:not([disabled]), [role="button"][tabindex="0"], input:not([disabled]):not([type="file"])',
    ));
    if (focusable.length === 0) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  const actionLabel = state === 'uploading' ? '가져오는 중…' : state === 'error' && file ? '다시 시도' : '일정 가져오기';

  return <div className="dialog-backdrop">
    <div className="import-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} onKeyDown={handleKeyDown}>
      <header className="dialog-header">
        <div><p className="eyebrow">ICS IMPORT</p><h2 id={titleId}>수업 일정 가져오기</h2></div>
        <button ref={closeRef} className="icon-button" type="button" aria-label="가져오기 창 닫기"
          onClick={onClose} disabled={state === 'uploading'}>×</button>
      </header>
      {state !== 'success' && <>
        <p className="dialog-description">학교 포털에서 내려받은 ICS 파일을 선택하세요. 기존 일정과 안전하게 병합합니다.</p>
        <div className="drop-zone" data-testid="ics-drop-zone" onDragOver={(event) => event.preventDefault()} onDrop={drop}>
          <input ref={inputRef} id="ics-file" className="visually-hidden" type="file"
            accept=".ics,text/calendar" aria-label="ICS 파일"
            onChange={(event) => chooseFile(event.target.files?.[0])} />
          <p>{file ? file.name : 'ICS 파일을 이곳에 놓거나'}</p>
          <label className="secondary-button" htmlFor="ics-file" role="button" tabIndex={0}
            onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') inputRef.current?.click(); }}>
            파일 선택
          </label>
          <small>최대 5MB · .ics 파일</small>
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        {file && <button className="primary-button import-submit" type="button" onClick={() => void submit()}
          disabled={state === 'uploading'}>{actionLabel}</button>}
      </>}
      {state === 'success' && result && <ImportResult result={result} />}
    </div>
  </div>;
}
