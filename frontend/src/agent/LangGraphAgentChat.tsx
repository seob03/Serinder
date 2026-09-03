import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  askSerinderAgent,
  AgentRequestError,
  type AgentNotice,
  type AgentPlannerItem,
  type AgentResponse,
  type AgentRequestOptions,
  type AgentNoticeData,
  type AgentPlannerData,
  type AgentTodoCandidate,
  type AgentFieldSpec,
  type AgentInputSchema,
} from '../api/agent';

const QUICK_PROMPTS = [
  '현재 공지 목록 보여줘',
  '이번 주 시간표와 Todo 보여줘',
];

interface AgentExchange {
  id: number;
  question: string;
  response?: AgentResponse;
  error?: string;
}

export function LangGraphAgentChat() {
  const [question, setQuestion] = useState('');
  const [exchanges, setExchanges] = useState<AgentExchange[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const threadIdRef = useRef<string | undefined>(undefined);
  const requestGeneration = useRef(0);
  const conversationRef = useRef<HTMLDivElement>(null);

  useEffect(() => () => {
    requestGeneration.current += 1;
  }, []);

  useEffect(() => {
    const conversation = conversationRef.current;
    if (!conversation) return;
    conversation.scrollTop = conversation.scrollHeight;
  }, [exchanges, loading]);

  async function sendQuestion(value: string, resumeOverride?: unknown) {
    const submitted = value.trim();
    if (!submitted || loading) return;
    const generation = ++requestGeneration.current;
    const latestResponse = exchanges[exchanges.length - 1]?.response;
    const options: AgentRequestOptions = { threadId: threadIdRef.current };
    const resume = resumeOverride !== undefined
      ? resumeOverride
      : buildResume(latestResponse, submitted);
    if (resume !== undefined) options.resume = resume;

    setLoading(true);
    setError('');
    setExchanges((current) => [...current, { id: generation, question: submitted }]);
    setQuestion('');
    try {
      const response = await askSerinderAgent(submitted, options);
      if (generation !== requestGeneration.current) return;
      if (response.threadId) threadIdRef.current = response.threadId;
      setExchanges((current) => current.map((exchange) => (
        exchange.id === generation ? { ...exchange, response } : exchange
      )));
    } catch (cause) {
      if (generation !== requestGeneration.current) return;
      const message = cause instanceof AgentRequestError
        ? cause.message
        : '답변을 가져오지 못했어요. 다시 시도해 주세요.';
      setExchanges((current) => current.map((exchange) => (
        exchange.id === generation ? { ...exchange, error: message } : exchange
      )));
      setError(message);
    } finally {
      if (generation === requestGeneration.current) setLoading(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void sendQuestion(question);
  }

  return <div className="agent-chat" aria-busy={loading}>
    <div className="agent-conversation" ref={conversationRef} aria-live="polite">
      {exchanges.length === 0 && !loading && <EmptyState onPrompt={(prompt) => void sendQuestion(prompt)} />}
      {exchanges.map((exchange) => <AgentExchangeView key={exchange.id} exchange={exchange}
        onFollowUp={(value, resume) => void sendQuestion(value, resume)} />)}
    </div>

    <form className="agent-composer" onSubmit={submit}>
      <label htmlFor="serinder-agent-question">Serinder AI 질문</label>
      <div className="agent-composer-row">
        <textarea id="serinder-agent-question" value={question} maxLength={1000} rows={2}
          placeholder="공지나 시간표에 대해 질문해 보세요"
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
            event.preventDefault();
            void sendQuestion(question);
          }} />
        <button className="primary-button" type="submit" aria-label="질문 보내기" title="질문 보내기"
          disabled={!question.trim() || loading}>
          <span aria-hidden="true">↑</span>
        </button>
      </div>
      <div className="agent-composer-footer">
        <span>읽기 전용으로 현재 계정의 데이터를 조회합니다.</span>
        <span>{question.length}/1000</span>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
    </form>
  </div>;
}

function buildResume(response: AgentResponse | undefined, submitted: string): unknown {
  if (!response || !response.status || !response.threadId) return undefined;
  if (response.status === 'awaiting_approval') {
    const approval = parseApproval(submitted);
    return approval === undefined ? submitted : { approved: approval };
  }
  if (response.status === 'needs_input') {
    if (response.metadata.selectionType === 'todo') return { selection: submitted };
    const fields = response.metadata.missingFields;
    if (Array.isArray(fields) && fields.length === 1) return submitted;
    return { message: submitted };
  }
  return undefined;
}

function parseApproval(value: string): boolean | undefined {
  const normalized = value.trim().toLowerCase();
  if (['승인', '확인', '진행', '예', '네', 'yes', 'y'].includes(normalized)) return true;
  if (['취소', '거절', '아니', '아니요', 'no', 'n'].includes(normalized)) return false;
  return undefined;
}

function EmptyState({ onPrompt }: { onPrompt(prompt: string): void }) {
  return <div className="agent-empty-state">
    <span className="agent-empty-icon" aria-hidden="true">✦</span>
    <strong>무엇을 확인해 볼까요?</strong>
    <p>로그인한 계정의 공지와 시간표·Todo를 바로 조회할 수 있어요.</p>
    <div className="agent-quick-prompts" aria-label="빠른 질문">
      {QUICK_PROMPTS.map((prompt) => <button key={prompt} type="button" className="agent-quick-prompt"
        onClick={() => onPrompt(prompt)}>{prompt}</button>)}
    </div>
  </div>;
}

function AgentExchangeView({ exchange, onFollowUp }: {
  exchange: AgentExchange;
  onFollowUp(value: string, resume?: unknown): void;
}) {
  const response = exchange.response;
  const isFollowUp = response?.status === 'needs_input' || response?.status === 'awaiting_approval';
  const inputSchema = response ? getInputSchema(response) : null;
  return <article className="agent-exchange">
    <div className="agent-message agent-user-message">
      <p>{exchange.question}</p>
    </div>
    <div className="agent-message agent-assistant-message">
      <div className="agent-message-meta">
        <span className="agent-message-agent"><span className="agent-mini-avatar" aria-hidden="true">✦</span>Serinder AI</span>
      </div>
      {response
        ? <p className={isFollowUp ? 'agent-answer agent-follow-up' : 'agent-answer'}
          role={isFollowUp ? 'status' : undefined}>{response.answer}</p>
        : exchange.error
          ? <p className="agent-inline-error">{exchange.error}</p>
          : <div className="agent-pending" role="status"><span className="agent-loading-dots" aria-hidden="true">•••</span> Agent가 자료를 확인하고 있어요</div>}
      {response && !isFollowUp && <AgentResult response={response} />}
      {response && isFollowUp && response.status === 'needs_input' && inputSchema && (
        <AgentFieldsForm formId={exchange.id} schema={inputSchema} onSubmit={onFollowUp} />
      )}
      {response && isFollowUp && <TodoCandidatePicker response={response} onSelect={onFollowUp} />}
    </div>
  </article>;
}

function getInputSchema(response: AgentResponse): AgentInputSchema | null {
  const raw = response.metadata.inputSchema;
  if (!raw || typeof raw !== 'object') return null;
  const candidate = raw as Partial<AgentInputSchema>;
  if (candidate.type !== 'fields' || !Array.isArray(candidate.fields)) return null;
  const fields = candidate.fields.filter((field): field is AgentFieldSpec => Boolean(
    field && typeof field === 'object'
      && typeof (field as AgentFieldSpec).name === 'string'
      && typeof (field as AgentFieldSpec).label === 'string'
      && ['text', 'date', 'time', 'number', 'textarea'].includes((field as AgentFieldSpec).type),
  ));
  if (fields.length === 0) return null;
  const presets = Array.isArray(candidate.presets)
    ? candidate.presets.filter((preset) => Boolean(
      preset && typeof preset === 'object'
        && typeof (preset as { label?: unknown }).label === 'string'
        && (preset as { values?: unknown }).values
        && typeof (preset as { values: unknown }).values === 'object',
    ))
    : undefined;
  return { type: 'fields', fields, presets };
}

function AgentFieldsForm({ formId, schema, onSubmit }: {
  formId: number;
  schema: AgentInputSchema;
  onSubmit(value: string, resume: Record<string, unknown>): void;
}) {
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(
    schema.fields.map((field) => [field.name, field.defaultValue === undefined ? '' : String(field.defaultValue)]),
  ));

  function applyPreset(preset: { values: Record<string, string | number> }) {
    setValues((current) => ({
      ...current,
      ...Object.fromEntries(Object.entries(preset.values).map(([key, value]) => [key, String(value)])),
    }));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const resume: Record<string, unknown> = {};
    const display = schema.fields.map((field) => {
      const value = values[field.name]?.trim() || '';
      resume[field.name] = field.type === 'number' && value ? Number(value) : value;
      return `${field.label}: ${value}`;
    }).join(', ');
    onSubmit(display, resume);
  }

  return <form className="agent-fields-form" aria-label="필수 정보 입력" onSubmit={submit}>
    {schema.presets && schema.presets.length > 0 && <div className="agent-field-presets" aria-label="빠른 기간 선택">
      <span>빠른 선택</span>
      {schema.presets.map((preset) => <button key={preset.label} type="button"
        onClick={() => applyPreset(preset)}>{preset.label}</button>)}
    </div>}
    <div className="agent-fields-grid">
      {schema.fields.map((field) => <label key={field.name} className="agent-field" htmlFor={`agent-field-${formId}-${field.name}`}>
        <span>{field.label}</span>
        {field.placeholder && <small>{field.placeholder}</small>}
        <input
          id={`agent-field-${formId}-${field.name}`}
          name={field.name}
          aria-label={field.label}
          type={field.type === 'textarea' ? 'text' : field.type}
          value={values[field.name] || ''}
          placeholder={field.placeholder}
          required={field.required !== false}
          min={field.min}
          max={field.max}
          step={field.step}
          onChange={(event) => setValues((current) => ({ ...current, [field.name]: event.target.value }))}
        />
      </label>)}
    </div>
    <button className="agent-fields-submit" type="submit">입력 완료</button>
  </form>;
}

function TodoCandidatePicker({ response, onSelect }: {
  response: AgentResponse;
  onSelect(value: string, resume?: unknown): void;
}) {
  const candidates = getTodoCandidates(response);
  if (response.metadata.selectionType !== 'todo' || candidates.length === 0) return null;
  return <section className="agent-todo-candidates" aria-label="Todo 선택지">
    <p>후보를 선택해 주세요.</p>
    <ol>
      {candidates.map((candidate) => <li key={candidate.choice}>
        <button type="button" onClick={() => onSelect(`${candidate.choice}번`)}>
          <span className="agent-todo-candidate-choice" aria-hidden="true">{candidate.choice}</span>
          <span className="agent-todo-candidate-copy">
            <strong>{candidate.title}</strong>
            <span>{candidate.courseName || candidate.subject || '과목 정보 없음'} · {formatCandidateLocation(candidate)}</span>
            {candidate.scheduledDate && <time dateTime={candidate.scheduledDate}>{formatDateOnly(candidate.scheduledDate)}</time>}
          </span>
        </button>
      </li>)}
    </ol>
  </section>;
}

function getTodoCandidates(response: AgentResponse): AgentTodoCandidate[] {
  const raw = response.metadata.candidateOptions;
  if (!Array.isArray(raw)) return [];
  return raw.filter((candidate): candidate is AgentTodoCandidate => Boolean(
    candidate && typeof candidate === 'object'
      && typeof (candidate as { choice?: unknown }).choice === 'number'
      && typeof (candidate as { title?: unknown }).title === 'string',
  ));
}

function formatCandidateLocation(candidate: AgentTodoCandidate): string {
  return candidate.location || (candidate.scheduledDate ? '시간표' : '보관함');
}

function AgentResult({ response }: { response: AgentResponse }) {
  if (response.intent === 'notice_list' && isNoticeData(response.data)) {
    return <NoticeResult data={response.data} />;
  }
  if (response.intent === 'planner_list' && isPlannerData(response.data)) {
    return <PlannerResult data={response.data} />;
  }
  return null;
}

function NoticeResult({ data }: { data: AgentNoticeData }) {
  return <section className="agent-result" aria-label="공지 목록">
    <header className="agent-result-header">
      <div><span className="agent-result-kicker">NOTICE LIST</span><strong>공지 목록</strong></div>
      <span className="agent-result-count">{data.notices.length}개</span>
    </header>
    {data.notices.length === 0 ? <p className="agent-result-empty">저장된 공지가 없어요.</p> :
      <ul className="agent-notice-list">
        {data.notices.map((notice) => <NoticeItem key={notice.id} notice={notice} />)}
      </ul>}
    {data.lastSyncedAt && <p className="agent-result-footnote">마지막 동기화 {formatDate(data.lastSyncedAt)}</p>}
  </section>;
}

function NoticeItem({ notice }: { notice: AgentNotice }) {
  const url = safeHttpUrl(notice.sourceUrl);
  const content = <>
    <span className="agent-result-item-course">{notice.courseName || '과목 정보 없음'}</span>
    <strong>{notice.title}</strong>
    <time dateTime={notice.publishedAt}>{formatDate(notice.publishedAt)}</time>
  </>;
  return <li>{url ? <a href={url} target="_blank" rel="noopener noreferrer">{content}<span className="agent-external-link" aria-hidden="true">↗</span></a> :
    <div className="agent-result-item">{content}</div>}</li>;
}

function PlannerResult({ data }: { data: AgentPlannerData }) {
  return <section className="agent-result" aria-label="시간표와 Todo">
    <header className="agent-result-header">
      <div><span className="agent-result-kicker">PLANNER</span><strong>조회 결과</strong></div>
      <span className="agent-result-period">{formatPeriod(data.from, data.to)}</span>
    </header>
    <div className="agent-planner-results">
      <PlannerResultGroup label="시간표 일정" items={data.scheduled} />
      <PlannerResultGroup label="미배치 Todo" items={data.library} />
    </div>
  </section>;
}

function PlannerResultGroup({ label, items }: { label: string; items: AgentPlannerItem[] }) {
  return <section className="agent-result-group" aria-label={label}>
    <header><strong>{label}</strong><span>{items.length}개</span></header>
    {items.length === 0 ? <p className="agent-result-empty">등록된 항목이 없어요.</p> :
      <ul className="agent-planner-list">
        {items.map((item) => <li key={(item.type ?? 'item') + '-' + item.id}>
          <span className="agent-planner-bullet" aria-hidden="true" />
          <div><strong>{item.title}</strong><span>{formatPlannerItem(item)}</span></div>
        </li>)}
      </ul>}
  </section>;
}

function isNoticeData(data: AgentResponse['data']): data is AgentNoticeData {
  return Boolean(data && typeof data === 'object' && 'notices' in data && Array.isArray(data.notices));
}

function isPlannerData(data: AgentResponse['data']): data is AgentPlannerData {
  return Boolean(data && typeof data === 'object' && 'scheduled' in data && 'library' in data
    && Array.isArray(data.scheduled) && Array.isArray(data.library));
}

function formatPlannerItem(item: AgentPlannerItem): string {
  const date = item.scheduledDate || item.startsAt;
  if (!date) return item.courseName || '날짜 정보 없음';
  if (item.allDay) return formatDateOnly(date) + (item.courseName ? ' · ' + item.courseName : '');
  const start = formatTime(item.startsAt);
  const end = formatTime(item.endsAt);
  const time = start ? start + (end ? '–' + end : '') : '';
  return formatDateOnly(date) + (time ? ' · ' + time : '') + (item.courseName ? ' · ' + item.courseName : '');
}

function formatPeriod(from: string, to: string): string {
  if (!from || !to) return '조회 기간';
  return formatDateOnly(from) + '–' + formatDateOnly(to);
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '날짜 정보 없음';
  return new Intl.DateTimeFormat('ko-KR', {
    month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Seoul',
  }).format(date);
}

function formatDateOnly(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '날짜 정보 없음';
  return new Intl.DateTimeFormat('ko-KR', {
    month: 'numeric', day: 'numeric', timeZone: 'Asia/Seoul',
  }).format(date);
}

function formatTime(value: string | null | undefined): string {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat('ko-KR', {
    hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Seoul',
  }).format(date);
}

function safeHttpUrl(value: string): string | null {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.toString() : null;
  } catch {
    return null;
  }
}
