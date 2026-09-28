import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import {
  connectEcampusSchedules,
  syncEcampusDocuments,
  syncEcampusNotices,
  type EcampusDocumentSyncResult,
  type EcampusNoticeSyncResult,
  type EcampusScheduleConnectionResult,
} from '../api/ecampus';
import { ApiRequestError } from '../api/client';

export type EcampusSyncMode = 'schedules' | 'documents' | 'notices';

type EcampusSyncResult =
  | { mode: 'schedules'; data: EcampusScheduleConnectionResult }
  | { mode: 'documents'; data: EcampusDocumentSyncResult }
  | { mode: 'notices'; data: EcampusNoticeSyncResult };

export interface EcampusSyncDialogProps {
  open: boolean;
  mode: EcampusSyncMode;
  onClose(): void;
  onSynced(mode: EcampusSyncMode): void;
}

export function EcampusSyncDialog({
  open,
  mode,
  onClose,
  onSynced,
}: EcampusSyncDialogProps) {
  const titleId = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const wasOpenRef = useRef(false);
  const requestGenerationRef = useRef(0);
  const [studentId, setStudentId] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<EcampusSyncResult | null>(null);

  useLayoutEffect(() => {
    requestGenerationRef.current += 1;
    return () => {
      requestGenerationRef.current += 1;
    };
  }, [open, mode]);

  useEffect(() => {
    if (open) {
      if (!wasOpenRef.current) {
        previousFocusRef.current =
          document.activeElement instanceof HTMLElement
            ? document.activeElement
            : null;
        queueMicrotask(() => closeRef.current?.focus());
      }
      setStudentId('');
      setPassword('');
      setBusy(false);
      setResult(null);
      setError('');
    } else {
      setStudentId('');
      setPassword('');
      setBusy(false);
      setError('');
      setResult(null);
      previousFocusRef.current?.focus();
      previousFocusRef.current = null;
    }
    wasOpenRef.current = open;
  }, [open, mode]);

  if (!open) return null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const requestGeneration = requestGenerationRef.current;
    setBusy(true);
    setError('');
    try {
      const synced = await synchronize(mode, studentId, password);
      if (requestGeneration !== requestGenerationRef.current) return;
      setStudentId('');
      setPassword('');
      setResult(synced);
      onSynced(mode);
    } catch (cause) {
      if (requestGeneration !== requestGenerationRef.current) return;
      setError(syncErrorMessage(cause, mode));
    } finally {
      if (requestGeneration === requestGenerationRef.current) setBusy(false);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
      closeDialog();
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

  function closeDialog() {
    requestGenerationRef.current += 1;
    onClose();
  }

  return <div className="dialog-backdrop">
    <div className="import-dialog ecampus-sync-dialog" role="dialog"
      aria-modal="true" aria-labelledby={titleId} onKeyDown={handleKeyDown}>
      <header className="dialog-header">
        <div>
          <p className="eyebrow">SEJONG ECAMPUS</p>
          <h2 id={titleId}>{modeTitle(mode)}</h2>
        </div>
        <button ref={closeRef} className="icon-button" type="button"
          aria-label={`${modeTitle(mode)} 창 닫기`}
          onClick={closeDialog}>×</button>
      </header>
      {result ? <SyncResult result={result} />
        : <form className="ecampus-sync-form" onSubmit={(event) => void submit(event)}>
          <p className="dialog-description">
            세종대학교 포털에 한 번 로그인해 {modeDescription(mode)}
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
            {busy ? '가져오는 중…' : modeTitle(mode)}
          </button>
        </form>}
    </div>
  </div>;
}

function SyncResult({ result }: { result: EcampusSyncResult }) {
  if (result.mode === 'schedules') {
    return <section className="ecampus-sync-result" aria-live="polite">
      <h3>일정 연결이 완료됐어요</h3>
      <p>{result.data.learningProgressAvailable === true
        ? `eCampus 일정과 학습 진도 ${result.data.learningProgressCourseCount ?? 0}과목을 연결했습니다.`
        : result.data.learningProgressAvailable === false
          ? '일정은 연결했지만 학습 진도를 가져오지 못했습니다. 잠시 후 연결을 다시 설정해 주세요.'
          : 'eCampus 일정을 세린더에 연결했습니다.'}</p>
      <ul className="import-counts">
        <li>일정 {result.data.scheduleCount}개</li>
      </ul>
      {result.data.autoRefreshEnabled && <p>1시간마다 자동으로 갱신됩니다.</p>}
    </section>;
  }

  if (result.mode === 'notices') {
    return <section className="ecampus-sync-result" aria-live="polite">
      <h3>{result.data.partial
        ? '일부 공지를 가져오지 못했어요'
        : '공지를 새로 가져왔어요'}</h3>
      <p>{result.data.partial
        ? '가져온 공지는 정상적으로 저장했습니다. 나머지는 잠시 후 다시 시도해 주세요.'
        : '최신 eCampus 공지를 세린더에 반영했습니다.'}</p>
      <ul className="import-counts">
        <li>공지 {result.data.noticeCount}개</li>
      </ul>
    </section>;
  }

  return <section className="ecampus-sync-result" aria-live="polite">
    <h3>{result.data.partial
      ? '일부 자료를 가져오지 못했어요'
      : '검색 자료를 가져왔어요'}</h3>
    <p>{result.data.partial
      ? '가져온 자료는 정상적으로 저장했습니다. 나머지는 잠시 후 다시 시도해 주세요.'
      : 'eCampus 검색 자료를 세린더에 반영했습니다.'}</p>
    <ul className="import-counts">
      <li>검색 자료 {result.data.documentCount}개</li>
    </ul>
  </section>;
}

async function synchronize(
  mode: EcampusSyncMode,
  studentId: string,
  password: string,
): Promise<EcampusSyncResult> {
  if (mode === 'schedules') {
    return { mode, data: await connectEcampusSchedules(studentId, password) };
  }
  if (mode === 'notices') {
    return { mode, data: await syncEcampusNotices(studentId, password) };
  }
  return { mode, data: await syncEcampusDocuments(studentId, password) };
}

function modeTitle(mode: EcampusSyncMode) {
  if (mode === 'schedules') return 'eCampus 일정 연결';
  if (mode === 'notices') return '공지 새로고침';
  return '검색 자료 가져오기';
}

function modeDescription(mode: EcampusSyncMode) {
  if (mode === 'schedules') return 'eCampus 일정을 연결합니다.';
  if (mode === 'notices') return '최신 공지만 빠르게 가져옵니다.';
  return 'eCampus 검색 자료를 가져옵니다.';
}

function syncErrorMessage(cause: unknown, mode: EcampusSyncMode) {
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
  if (mode === 'schedules') {
    return 'eCampus 일정을 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
  if (mode === 'notices') {
    return 'eCampus 공지를 새로 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
  return 'eCampus 검색 자료를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.';
}
