import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import { syncEcampus, type EcampusSyncResult } from '../api/ecampus';
import { ApiRequestError } from '../api/client';

export interface EcampusSyncDialogProps {
  open: boolean;
  onClose(): void;
  onSynced(): void;
}

export function EcampusSyncDialog({
  open,
  onClose,
  onSynced,
}: EcampusSyncDialogProps) {
  const titleId = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const [studentId, setStudentId] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<EcampusSyncResult | null>(null);

  useEffect(() => {
    if (open) {
      previousFocusRef.current =
        document.activeElement instanceof HTMLElement
          ? document.activeElement
          : null;
      setResult(null);
      setError('');
      queueMicrotask(() => closeRef.current?.focus());
      return;
    }
    setStudentId('');
    setPassword('');
    setBusy(false);
    setError('');
    setResult(null);
    previousFocusRef.current?.focus();
    previousFocusRef.current = null;
  }, [open]);

  if (!open) return null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const synced = await syncEcampus(studentId, password);
      setStudentId('');
      setPassword('');
      setResult(synced);
      onSynced();
    } catch (cause) {
      setError(syncErrorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
      onClose();
      return;
    }
    if (event.key !== 'Tab') return;
    const focusable = Array.from(
      event.currentTarget.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled])',
      ),
    );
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

  return <div className="dialog-backdrop">
    <div className="import-dialog ecampus-sync-dialog" role="dialog"
      aria-modal="true" aria-labelledby={titleId} onKeyDown={handleKeyDown}>
      <header className="dialog-header">
        <div>
          <p className="eyebrow">SEJONG ECAMPUS</p>
          <h2 id={titleId}>eCampus 동기화</h2>
        </div>
        <button ref={closeRef} className="icon-button" type="button"
          aria-label="eCampus 동기화 창 닫기" onClick={onClose}>×</button>
      </header>
      {result ? <SyncResult result={result} />
        : <form className="ecampus-sync-form" onSubmit={(event) => void submit(event)}>
          <p className="dialog-description">
            세종대학교 포털에 한 번 로그인해 eCampus 일정을 가져옵니다.
            입력한 계정과 외부 로그인 세션은 동기화가 끝나면 저장하지 않고 폐기합니다.
          </p>
          <label htmlFor={`${titleId}-student-id`}>학번</label>
          <input id={`${titleId}-student-id`} aria-label="세종대학교 학번"
            autoComplete="off" inputMode="numeric" maxLength={32} required
            value={studentId}
            onChange={(event) => setStudentId(event.target.value)} />
          <label htmlFor={`${titleId}-password`}>비밀번호</label>
          <input id={`${titleId}-password`} aria-label="세종대학교 비밀번호"
            type="password" autoComplete="off" maxLength={256} required
            value={password}
            onChange={(event) => setPassword(event.target.value)} />
          <p className="credential-notice">
            세종 포털과 집현캠퍼스에 접속하는 동안만 사용합니다.
          </p>
          {error && <p className="integration-error" role="alert">{error}</p>}
          <button className="primary-button" type="submit"
            disabled={busy || !studentId || !password}>
            {busy ? '가져오는 중…' : 'eCampus 일정 가져오기'}
          </button>
        </form>}
    </div>
  </div>;
}

function SyncResult({ result }: { result: EcampusSyncResult }) {
  return <section className="ecampus-sync-result" aria-live="polite">
    <h3>{result.partial
      ? '일부 자료를 가져오지 못했어요'
      : '동기화가 완료됐어요'}</h3>
    <p>{result.partial
      ? '가져온 자료는 정상적으로 저장했습니다. 나머지는 잠시 후 다시 시도해 주세요.'
      : 'eCampus에서 가져온 내용을 세린더에 반영했습니다.'}</p>
    <ul className="import-counts">
      <li>일정 {result.scheduleCount}개</li>
      <li>검색 자료 {result.documentCount}개</li>
    </ul>
  </section>;
}

function syncErrorMessage(cause: unknown) {
  if (cause instanceof ApiRequestError) {
    if (cause.error.code === 'ECAMPUS_INVALID_CREDENTIALS') {
      return '학번과 비밀번호를 확인해 주세요.';
    }
    if (cause.error.code === 'ECAMPUS_PORTAL_LOGIN_FAILED') {
      return '세종 포털 로그인에 실패했습니다. 잠시 후 다시 시도해 주세요.';
    }
    if (cause.error.code === 'ECAMPUS_SSO_FAILED') {
      return '집현캠퍼스 연결에 실패했습니다. 잠시 후 다시 시도해 주세요.';
    }
    if (cause.status === 502) {
      return '세종대학교 연결이 원활하지 않습니다. 잠시 후 다시 시도해 주세요.';
    }
  }
  return 'eCampus 일정을 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.';
}
