import { useEffect, useId, useRef, useState, type DragEvent, type FormEvent, type KeyboardEvent, type RefObject } from 'react';
import { uploadCalendar, type CalendarSubscription, type ImportResult as ImportResultData } from '../api/calendar';
import { ApiRequestError } from '../api/client';
import { ImportResult } from './ImportResult';

type ImportState = 'idle' | 'ready' | 'uploading' | 'success' | 'error';
type IntegrationTab = 'file' | 'url';

export interface CalendarIntegrationDialogProps {
  open: boolean;
  subscription: CalendarSubscription;
  onClose(): void;
  onImported(): void;
  onSaveSubscription(url: string): Promise<void>;
  onRefreshSubscription(): Promise<void>;
  onDeleteSubscription(): Promise<void>;
}

const MAX_FILE_SIZE = 5 * 1024 * 1024;

export function CalendarIntegrationDialog(props: CalendarIntegrationDialogProps) {
  const titleId = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const fileTabRef = useRef<HTMLButtonElement>(null);
  const urlTabRef = useRef<HTMLButtonElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const [tab, setTab] = useState<IntegrationTab>('file');
  const fileTabId = `${titleId}-file-tab`;
  const urlTabId = `${titleId}-url-tab`;

  useEffect(() => {
    if (props.open) {
      previousFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      setTab('file');
      queueMicrotask(() => closeRef.current?.focus());
      return;
    }
    previousFocusRef.current?.focus();
    previousFocusRef.current = null;
  }, [props.open]);

  if (!props.open) return null;

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
      props.onClose();
      return;
    }
    if (event.key !== 'Tab') return;
    const focusable = Array.from(event.currentTarget.querySelectorAll<HTMLElement>(
      'button:not([disabled]), [role="button"][tabindex="0"], input:not([disabled]):not([type="file"])',
    )).filter((element) => !element.closest('[hidden]'));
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
    <div className="import-dialog integration-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId}
      onKeyDown={handleKeyDown}>
      <header className="dialog-header">
        <div><p className="eyebrow">CALENDAR SYNC</p><h2 id={titleId}>ICS 일정 연동</h2></div>
        <button ref={closeRef} className="icon-button" type="button" aria-label="ICS 연동 창 닫기"
          onClick={props.onClose}>×</button>
      </header>
      <p className="dialog-description">파일을 한 번 가져오거나, 학교 캘린더 URL을 연결해 최신 일정을 계속 받아보세요.</p>
      <div className="integration-tabs" role="tablist" aria-label="ICS 연동 방식">
        <button ref={fileTabRef} id={fileTabId} type="button" role="tab" aria-selected={tab === 'file'}
          aria-controls="integration-file-panel" tabIndex={tab === 'file' ? 0 : -1}
          onKeyDown={(event) => moveTab(event, 'url', urlTabRef)} onClick={() => setTab('file')}>ICS 파일 가져오기</button>
        <button ref={urlTabRef} id={urlTabId} type="button" role="tab" aria-selected={tab === 'url'}
          aria-controls="integration-url-panel" tabIndex={tab === 'url' ? 0 : -1}
          onKeyDown={(event) => moveTab(event, 'file', fileTabRef)} onClick={() => setTab('url')}>URL 자동 구독</button>
      </div>
      <section id="integration-file-panel" role="tabpanel" aria-labelledby={fileTabId} hidden={tab !== 'file'}>
        <FileImportPanel onImported={props.onImported} />
      </section>
      <section id="integration-url-panel" role="tabpanel" aria-labelledby={urlTabId} hidden={tab !== 'url'}>
        <SubscriptionPanel subscription={props.subscription} onSave={props.onSaveSubscription}
          onRefresh={props.onRefreshSubscription} onDelete={props.onDeleteSubscription} />
      </section>
    </div>
  </div>;

  function moveTab(event: KeyboardEvent<HTMLButtonElement>, nextTab: IntegrationTab,
    nextRef: RefObject<HTMLButtonElement | null>) {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    setTab(nextTab);
    queueMicrotask(() => nextRef.current?.focus());
  }
}

function FileImportPanel({ onImported }: { onImported(): void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<ImportState>('idle');
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState('');
  const [result, setResult] = useState<ImportResultData | null>(null);

  function chooseFile(candidate?: File) {
    setError('');
    setResult(null);
    if (!candidate) return;
    if (!candidate.name.toLowerCase().endsWith('.ics')) {
      setFile(null); setState('error'); setError('ICS 파일만 선택할 수 있습니다.'); return;
    }
    if (candidate.size > MAX_FILE_SIZE) {
      setFile(null); setState('error'); setError('ICS 파일은 5MB 이하만 선택할 수 있습니다.'); return;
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

  if (state === 'success' && result) return <ImportResult result={result} />;
  const actionLabel = state === 'uploading' ? '가져오는 중…' : state === 'error' && file ? '다시 시도' : '일정 가져오기';

  return <div className="integration-panel-content">
    <div className="drop-zone" data-testid="ics-drop-zone" onDragOver={(event) => event.preventDefault()} onDrop={drop}>
      <input ref={inputRef} id="ics-file" className="visually-hidden" type="file" accept=".ics,text/calendar"
        aria-label="ICS 파일" onChange={(event) => chooseFile(event.target.files?.[0])} />
      <div className="drop-zone-icon" aria-hidden="true">↓</div>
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
  </div>;
}

interface SubscriptionPanelProps {
  subscription: CalendarSubscription;
  onSave(url: string): Promise<void>;
  onRefresh(): Promise<void>;
  onDelete(): Promise<void>;
}

function SubscriptionPanel({ subscription, onSave, onRefresh, onDelete }: SubscriptionPanelProps) {
  const [url, setUrl] = useState('');
  const [busy, setBusy] = useState<'save' | 'refresh' | 'delete' | null>(null);
  const [error, setError] = useState('');

  async function run(action: NonNullable<typeof busy>, operation: () => Promise<void>) {
    setBusy(action);
    setError('');
    try { await operation(); }
    catch { setError(action === 'save' ? 'URL을 저장하지 못했습니다.' : action === 'refresh' ? '일정을 갱신하지 못했습니다.' : '구독을 삭제하지 못했습니다.'); }
    finally { setBusy(null); }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void run('save', async () => { await onSave(url); setUrl(''); });
  }

  return <div className="integration-panel-content subscription-panel">
    {subscription.configured && <div className="subscription-status-card">
      <div className="subscription-status-heading">
        <span className={`subscription-status-dot ${subscription.active === false ? 'is-error' : ''}`} aria-hidden="true" />
        <strong>{subscription.active === false ? '갱신 확인 필요' : '자동 갱신 중'}</strong>
      </div>
      <p className="masked-url">{subscription.maskedUrl}</p>
      {subscription.lastRefreshedAt && <small>마지막 갱신 · {formatDateTime(subscription.lastRefreshedAt)}</small>}
      {(subscription.created !== undefined || subscription.updated !== undefined) &&
        <p className="subscription-summary">새 일정 {subscription.created ?? 0}개 · 변경 {subscription.updated ?? 0}개</p>}
      {subscription.lastError && <p className="integration-error" role="alert">{subscription.lastError}</p>}
      <div className="subscription-actions">
        <button className="secondary-button" type="button" disabled={busy !== null}
          onClick={() => void run('refresh', onRefresh)}>{busy === 'refresh' ? '갱신 중…' : '지금 새로고침'}</button>
        <button className="danger-button" type="button" disabled={busy !== null}
          onClick={() => void run('delete', onDelete)}>{busy === 'delete' ? '삭제 중…' : '구독 삭제'}</button>
      </div>
    </div>}
    <form className="subscription-form" onSubmit={submit}>
      <label htmlFor="subscription-url">{subscription.configured ? '다른 URL로 교체' : '학교 캘린더 URL'}</label>
      <p>URL에 포함된 인증 정보는 서버에서 암호화해 보관합니다.</p>
      <div className="subscription-input-row">
        <input id="subscription-url" aria-label="ICS 구독 URL" type="url" required value={url}
          placeholder="https://ecampus.sejong.ac.kr/calendar/export_execute.php?..."
          onChange={(event) => setUrl(event.target.value)} />
        <button className="primary-button" type="submit" disabled={busy !== null}>
          {busy === 'save' ? '연결 중…' : subscription.configured ? 'URL 교체' : '자동 구독 시작'}
        </button>
      </div>
    </form>
    {error && <p className="integration-error" role="alert">{error}</p>}
  </div>;
}

function formatDateTime(value: string) {
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit',
  }).format(new Date(value));
}
