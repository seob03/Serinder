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
  getEcampusSyncJob,
  startEcampusNoticeJob,
  startEcampusScheduleJob,
  syncEcampusDocuments,
  type EcampusDocumentSyncResult,
  type EcampusNoticeSyncResult,
  type EcampusScheduleConnectionResult,
  type EcampusSyncJob,
  type EcampusSyncStep,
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
  const [job, setJob] = useState<EcampusSyncJob | null>(null);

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
      setJob(null);
      setError('');
    } else {
      setStudentId('');
      setPassword('');
      setBusy(false);
      setError('');
      setResult(null);
      setJob(null);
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
    setJob(null);
    setError('');
    try {
      const synced = mode === 'documents'
        ? await synchronizeDocuments(studentId, password)
        : await synchronizeWithProgress(
          mode,
          studentId,
          password,
          requestGeneration,
          requestGenerationRef,
          setJob,
        );
      if (requestGeneration !== requestGenerationRef.current) return;
      setStudentId('');
      setPassword('');
      setResult(synced);
      onSynced(mode);
    } catch (cause) {
      if (requestGeneration !== requestGenerationRef.current) return;
      setJob(null);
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
      {result?.mode === 'documents' ? <SyncResult result={result} />
        : result ? <SyncProgress mode={result.mode} job={job} result={result} />
        : busy && mode !== 'documents' ? <SyncProgress mode={mode} job={job} />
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

function SyncProgress({
  mode,
  job,
  result = null,
}: {
  mode: Exclude<EcampusSyncMode, 'documents'>;
  job: EcampusSyncJob | null;
  result?: Extract<EcampusSyncResult, { mode: 'schedules' | 'notices' }> | null;
}) {
  const steps = progressSteps(mode);
  const completed = result !== null;
  const partial = result?.mode === 'notices' && result.data.partial;
  const currentStep = job?.step ?? 'AUTHENTICATING';
  const currentIndex = completed
    ? steps.length - 1
    : Math.max(0, steps.findIndex(({ step }) => step === currentStep));
  const totalSteps = job?.totalSteps ?? steps.length;
  const completedSteps = completed ? totalSteps : (job?.completedSteps ?? 0);
  const elapsedSeconds = job?.elapsedSeconds ?? 0;
  const heading = completed
    ? completionHeading(result)
    : mode === 'schedules' ? 'eCampus 일정 연결 중' : '공지 새로고침 중';
  const message = completed ? completionMessage(result) : stepMessage(currentStep);

  return <section className={`ecampus-sync-progress${completed
    ? ` ecampus-sync-progress--complete${partial ? ' ecampus-sync-progress--partial' : ''}`
    : ''}`} aria-live="polite">
    <div className="sync-progress-heading">
      <div>
        <p className="sync-progress-kicker">{completed
          ? partial ? '일부 완료' : mode === 'schedules' ? '연결 완료' : '새로고침 완료'
          : '연결 진행 상태'}</p>
        <h3>{heading}</h3>
      </div>
      <span>{completed ? partial ? '일부 완료' : '완료'
        : `${currentIndex + 1} / ${totalSteps}단계`}</span>
    </div>
    <p className="sync-progress-message">{message}</p>
    <div className="sync-progress-track" role="progressbar"
      aria-label={`${modeTitle(mode)} 진행률`}
      aria-valuemin={0} aria-valuemax={totalSteps} aria-valuenow={completedSteps}>
      <span style={{ width: `${Math.max(6, completedSteps / totalSteps * 100)}%` }} />
    </div>
    <ol className="sync-step-list">
      {steps.map(({ step, label }, index) => {
        const state = completed || index < currentIndex ? 'complete'
          : index === currentIndex ? 'current' : 'upcoming';
        return <li key={step} className={`sync-step sync-step--${state}`}>
          <span className="sync-step-marker" aria-hidden="true">
            {state === 'complete' ? '✓' : index + 1}
          </span>
          <span>{label}</span>
        </li>;
      })}
    </ol>
    {completed ? <CompletionSummary result={result} />
      : <p className="sync-progress-time">
        {elapsedSeconds > 0 ? `${elapsedSeconds}초 경과 · ` : ''}
        {elapsedSeconds >= 30
          ? '평소보다 오래 걸리고 있지만 연결은 계속 진행 중입니다.'
          : 'eCampus 응답에 따라 잠시 시간이 걸릴 수 있어요.'}
      </p>}
  </section>;
}

function CompletionSummary({
  result,
}: {
  result: Extract<EcampusSyncResult, { mode: 'schedules' | 'notices' }>;
}) {
  if (result.mode === 'schedules') {
    return <div className="sync-progress-result">
      <strong>일정 {result.data.scheduleCount}개</strong>
      {result.data.autoRefreshEnabled && <span>1시간마다 자동으로 갱신됩니다.</span>}
    </div>;
  }
  return <div className="sync-progress-result">
    <strong>공지 {result.data.noticeCount}개</strong>
    <span>{result.data.partial
      ? '가져온 공지는 정상적으로 저장했습니다.'
      : '최신 공지를 Serinder에 반영했습니다.'}</span>
  </div>;
}

function completionHeading(
  result: Extract<EcampusSyncResult, { mode: 'schedules' | 'notices' }>,
) {
  if (result.mode === 'schedules') return '일정 연결이 완료됐어요';
  return result.data.partial ? '일부 공지를 가져오지 못했어요' : '공지를 새로 가져왔어요';
}

function completionMessage(
  result: Extract<EcampusSyncResult, { mode: 'schedules' | 'notices' }>,
) {
  if (result.mode === 'schedules') return 'eCampus 일정을 Serinder에 연결했습니다.';
  return result.data.partial
    ? '가져온 공지는 저장했습니다. 나머지는 잠시 후 다시 시도해 주세요.'
    : '최신 eCampus 공지를 Serinder에 반영했습니다.';
}

function SyncResult({
  result,
}: {
  result: Extract<EcampusSyncResult, { mode: 'documents' }>;
}) {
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

async function synchronizeDocuments(
  studentId: string,
  password: string,
): Promise<EcampusSyncResult> {
  return { mode: 'documents', data: await syncEcampusDocuments(studentId, password) };
}

async function synchronizeWithProgress(
  mode: Exclude<EcampusSyncMode, 'documents'>,
  studentId: string,
  password: string,
  requestGeneration: number,
  requestGenerationRef: { current: number },
  reportJob: (job: EcampusSyncJob) => void,
): Promise<EcampusSyncResult> {
  let job = mode === 'schedules'
    ? await startEcampusScheduleJob(studentId, password)
    : await startEcampusNoticeJob(studentId, password);
  if (requestGeneration !== requestGenerationRef.current) {
    throw new StaleSyncRequest();
  }
  reportJob(job);

  while (job.status === 'QUEUED' || job.status === 'RUNNING') {
    await delay(800);
    if (requestGeneration !== requestGenerationRef.current) {
      throw new StaleSyncRequest();
    }
    job = await getEcampusSyncJob(job.jobId);
    if (requestGeneration !== requestGenerationRef.current) {
      throw new StaleSyncRequest();
    }
    reportJob(job);
  }

  if (job.status === 'FAILED') {
    throw new EcampusSyncJobFailure(job.errorCode ?? 'ECAMPUS_SYNC_FAILED');
  }
  if (mode === 'schedules') {
    return { mode, data: {
      scheduleCount: job.scheduleCount ?? 0,
      autoRefreshEnabled: job.autoRefreshEnabled ?? false,
      lastRefreshedAt: job.lastRefreshedAt ?? undefined,
    } };
  }
  return { mode, data: {
    noticeCount: job.noticeCount ?? 0,
    partial: job.partial ?? false,
  } };
}

function progressSteps(mode: Exclude<EcampusSyncMode, 'documents'>) {
  if (mode === 'schedules') {
    return [
      { step: 'AUTHENTICATING' as const, label: '포털 로그인' },
      { step: 'FETCHING_CALENDAR' as const, label: 'eCampus 일정 가져오기' },
      { step: 'DISCOVERING_COURSES' as const, label: '수강 과목 확인' },
      { step: 'IMPORTING_SCHEDULES' as const, label: 'Serinder에 일정 반영' },
    ];
  }
  return [
    { step: 'AUTHENTICATING' as const, label: '포털 로그인' },
    { step: 'COLLECTING_NOTICES' as const, label: '최신 공지 가져오기' },
    { step: 'INDEXING_NOTICES' as const, label: 'Serinder에 공지 반영' },
  ];
}

function stepMessage(step: EcampusSyncStep) {
  const messages: Record<EcampusSyncStep, string> = {
    AUTHENTICATING: '세종 포털에 로그인하고 있어요',
    FETCHING_CALENDAR: 'eCampus 일정을 가져오고 있어요',
    DISCOVERING_COURSES: '수강 과목을 확인하고 있어요',
    IMPORTING_SCHEDULES: 'Serinder에 일정을 반영하고 있어요',
    COLLECTING_NOTICES: '최신 공지를 모으고 있어요',
    INDEXING_NOTICES: '공지 내용을 Serinder에 반영하고 있어요',
  };
  return messages[step];
}

function delay(milliseconds: number) {
  return new Promise<void>((resolve) => window.setTimeout(resolve, milliseconds));
}

class EcampusSyncJobFailure extends Error {
  constructor(readonly code: string) {
    super(code);
  }
}

class StaleSyncRequest extends Error {}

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
  if (cause instanceof EcampusSyncJobFailure) {
    return syncJobErrorMessage(cause.code, mode);
  }
  if (cause instanceof ApiRequestError) {
    const knownMessage = syncJobErrorMessage(cause.error.code, mode, false);
    if (knownMessage) return knownMessage;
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

function syncJobErrorMessage(
  code: string,
  mode: EcampusSyncMode,
  fallback = true,
) {
  if (code === 'ECAMPUS_INVALID_CREDENTIALS') {
    return '학번과 비밀번호를 확인해 주세요.';
  }
  if (code === 'ECAMPUS_PORTAL_LOGIN_FAILED') {
    return '세종 포털 로그인에 실패했습니다. 잠시 후 다시 시도해 주세요.';
  }
  if (code === 'ECAMPUS_SSO_FAILED') {
    return '집현캠퍼스 연결에 실패했습니다. 잠시 후 다시 시도해 주세요.';
  }
  if (!fallback) return '';
  if (mode === 'schedules') {
    return 'eCampus 일정을 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
  return 'eCampus 공지를 새로 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.';
}
