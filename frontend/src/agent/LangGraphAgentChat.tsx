import { useEffect, useRef, useState, type FormEvent } from 'react';
import { createPortal } from 'react-dom';
import {
  askSerinderAgent,
  AgentRequestError,
  createAgentThread,
  deleteAgentThread,
  getAgentThreadMessages,
  listAgentThreads,
  renameAgentThread,
  isAgentStatus,
  type AgentV3Resume,
  type AgentNotice,
  type AgentChatMessage,
  type AgentDeadlineItem,
  type AgentDeadlineResultData,
  type AgentFreeSlot,
  type AgentPlannerItem,
  type AgentResponse,
  type AgentRequestOptions,
  type AgentScheduleAnalysis,
  type AgentScheduleAnalysisResultData,
  type AgentThread,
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

export function LangGraphAgentChat({ threadSidebarMount }: {
  threadSidebarMount?: HTMLElement | null;
} = {}) {
  const [question, setQuestion] = useState('');
  const [exchanges, setExchanges] = useState<AgentExchange[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [threads, setThreads] = useState<AgentThread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | undefined>();
  const [roomLoading, setRoomLoading] = useState(false);
  const [openThreadMenuId, setOpenThreadMenuId] = useState<string | null>(null);
  const [editingThreadId, setEditingThreadId] = useState<string | null>(null);
  const [editingThreadTitle, setEditingThreadTitle] = useState('');
  const threadIdRef = useRef<string | undefined>(undefined);
  const activeResponseRef = useRef<AgentResponse | undefined>(undefined);
  const loadingRef = useRef(false);
  const hasSentRef = useRef(false);
  const requestGeneration = useRef(0);
  const exchangeSequence = useRef(0);
  const conversationRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // Defer the room lookup one macrotask. If a user submits immediately after
    // first paint, the query can create its room without racing this hydrate.
    const timer = window.setTimeout(() => {
      if (loadingRef.current || threadIdRef.current || hasSentRef.current) return;
      void hydrateRooms();
    }, 0);
    return () => {
      window.clearTimeout(timer);
      requestGeneration.current += 1;
      activeResponseRef.current = undefined;
    };
  }, []);

  useEffect(() => {
    const conversation = conversationRef.current;
    if (!conversation) return;
    conversation.scrollTop = conversation.scrollHeight;
  }, [exchanges, loading]);

  function isActiveFollowUp(response: AgentResponse | undefined): boolean {
    return Boolean(response && response === activeResponseRef.current
      && response.threadId && response.threadId === threadIdRef.current
      && (response.status === 'needs_input' || response.status === 'awaiting_approval'));
  }

  async function sendQuestion(value: string, resumeOverride?: unknown, sourceResponse?: AgentResponse) {
    const submitted = value.trim();
    if (!submitted || loadingRef.current || roomLoading) return;
    if (sourceResponse && !isActiveFollowUp(sourceResponse)) return;
    const latestResponse = sourceResponse ?? activeResponseRef.current;
    const options: AgentRequestOptions = { threadId: threadIdRef.current };
    try {
      const resume = buildResume(latestResponse, submitted, resumeOverride);
      if (resume !== undefined) options.resume = resume;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '입력 요청을 확인하지 못했어요.');
      return;
    }
    const generation = ++requestGeneration.current;

    loadingRef.current = true;
    hasSentRef.current = true;
    setLoading(true);
    setError('');
    setExchanges((current) => [...current, { id: generation, question: submitted }]);
    setQuestion('');
    try {
      const response = await askSerinderAgent(submitted, options);
      if (generation !== requestGeneration.current) return;
      activeResponseRef.current = response;
      if (response.threadId) {
        threadIdRef.current = response.threadId;
        setActiveThreadId(response.threadId);
        setThreads((current) => upsertThread(current, response.threadId!, submitted));
      }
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
      if (generation === requestGeneration.current) {
        loadingRef.current = false;
        setLoading(false);
      }
    }
  }

  async function hydrateRooms() {
    setRoomLoading(true);
    try {
      const loaded = await listAgentThreads();
      setThreads(loaded);
      if (loaded.length > 0 && !threadIdRef.current) {
        await selectThread(loaded[0].threadId);
      }
    } catch (cause) {
      // The chat remains usable when the optional history endpoint is offline;
      // the first query will still create a server-side room.
      if (cause instanceof AgentRequestError && cause.code === 'AUTH_REQUIRED') {
        setError(cause.message);
      }
    } finally {
      setRoomLoading(false);
    }
  }

  async function selectThread(threadId: string) {
    const generation = ++requestGeneration.current;
    threadIdRef.current = threadId;
    activeResponseRef.current = undefined;
    // The previous room's request no longer owns the visible loading state.
    loadingRef.current = false;
    setLoading(false);
    setActiveThreadId(threadId);
    setRoomLoading(true);
    setError('');
    try {
      const messages = await getAgentThreadMessages(threadId);
      if (generation !== requestGeneration.current) return;
      const restored = exchangesFromMessages(messages);
      activeResponseRef.current = restored[restored.length - 1]?.response;
      setExchanges(restored);
      exchangeSequence.current = messages.length;
    } catch (cause) {
      if (generation !== requestGeneration.current) return;
      setError(cause instanceof AgentRequestError ? cause.message : '대화 기록을 불러오지 못했어요.');
    } finally {
      if (generation === requestGeneration.current) setRoomLoading(false);
    }
  }

  async function createRoom() {
    if (loading || roomLoading) return;
    setRoomLoading(true);
    try {
      const room = await createAgentThread();
      threadIdRef.current = room.threadId;
      activeResponseRef.current = undefined;
      setActiveThreadId(room.threadId);
      setThreads((current) => [room, ...current.filter((item) => item.threadId !== room.threadId)]);
      setExchanges([]);
      setQuestion('');
      setError('');
      requestGeneration.current += 1;
    } catch (cause) {
      setError(cause instanceof AgentRequestError ? cause.message : '새 채팅방을 만들지 못했어요.');
    } finally {
      setRoomLoading(false);
    }
  }

  function beginRename(thread: AgentThread) {
    setOpenThreadMenuId(null);
    setEditingThreadId(thread.threadId);
    setEditingThreadTitle(thread.title);
  }

  async function saveRename(threadId: string) {
    const nextTitle = editingThreadTitle.trim();
    if (!nextTitle || roomLoading) return;
    setRoomLoading(true);
    try {
      const renamed = await renameAgentThread(threadId, nextTitle);
      setThreads((current) => current.map((thread) => (
        thread.threadId === threadId ? renamed : thread
      )));
      setEditingThreadId(null);
      setEditingThreadTitle('');
    } catch (cause) {
      setError(cause instanceof AgentRequestError ? cause.message : '채팅방 이름을 바꾸지 못했어요.');
    } finally {
      setRoomLoading(false);
    }
  }

  async function removeRoom(threadId: string) {
    if (roomLoading) return;
    setOpenThreadMenuId(null);
    setRoomLoading(true);
    try {
      await deleteAgentThread(threadId);
      const remaining = threads.filter((thread) => thread.threadId !== threadId);
      setThreads(remaining);
      if (threadIdRef.current === threadId) {
        threadIdRef.current = undefined;
        activeResponseRef.current = undefined;
        setActiveThreadId(undefined);
        setExchanges([]);
        if (remaining[0]) {
          // Selecting the next room also restores its persisted messages.
          setRoomLoading(false);
          await selectThread(remaining[0].threadId);
          return;
        }
      }
      if (editingThreadId === threadId) setEditingThreadId(null);
    } catch (cause) {
      setError(cause instanceof AgentRequestError ? cause.message : '채팅방을 삭제하지 못했어요.');
    } finally {
      setRoomLoading(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void sendQuestion(question);
  }

  const threadSidebar = <AgentThreadSidebar
    threads={threads}
    activeThreadId={activeThreadId}
    loading={roomLoading}
    openMenuId={openThreadMenuId}
    editingThreadId={editingThreadId}
    editingTitle={editingThreadTitle}
    onSelect={(threadId) => {
      setOpenThreadMenuId(null);
      void selectThread(threadId);
    }}
    onCreate={() => void createRoom()}
    onToggleMenu={(threadId) => setOpenThreadMenuId((current) => current === threadId ? null : threadId)}
    onBeginRename={beginRename}
    onEditingTitleChange={setEditingThreadTitle}
    onSaveRename={(threadId) => void saveRename(threadId)}
    onCancelRename={() => setEditingThreadId(null)}
    onDelete={(threadId) => void removeRoom(threadId)}
  />;
  const renderInlineSidebar = threadSidebarMount === undefined;

  return <div className="agent-chat" aria-busy={loading || roomLoading}>
    {threadSidebarMount
      ? createPortal(threadSidebar, threadSidebarMount)
      : renderInlineSidebar ? threadSidebar : null}
    <div className="agent-chat-main">
        <div className="agent-conversation" ref={conversationRef} aria-live="polite">
          {exchanges.length === 0 && !loading && <EmptyState onPrompt={(prompt) => void sendQuestion(prompt)} />}
          {exchanges.map((exchange) => <AgentExchangeView key={exchange.id} exchange={exchange}
            followUpDisabled={loading || roomLoading || !isActiveFollowUp(exchange.response)}
            onFollowUp={(value, resume) => void sendQuestion(value, resume, exchange.response)} />)}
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
          disabled={!question.trim() || loading || roomLoading}>
          <span aria-hidden="true">↑</span>
        </button>
      </div>
      <div className="agent-composer-footer">
        <span>읽기 전용으로 현재 계정의 데이터를 조회합니다.</span>
        <span>{question.length}/1000</span>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
        </form>
    </div>
  </div>;
}

function buildResume(response: AgentResponse | undefined, submitted: string, override?: unknown): unknown {
  if (response?.metadata.graphVersion === 'v3') {
    if (!response.threadId || !['needs_input', 'awaiting_approval'].includes(response.status)) return undefined;
    const interruptId = response.metadata.interruptId;
    if (typeof interruptId !== 'string' || !interruptId.trim()) {
      throw new AgentRequestError('입력 요청 식별자가 없어요. 대화 기록을 다시 불러와 주세요.', 'INVALID_RESPONSE');
    }
    if (override && typeof override === 'object') return { ...override, interruptId };
    let reply: AgentV3Resume = { interruptId, text: submitted };
    const intentChange = /^(?:요청|의도)\s*변경\s*:\s*(.+)$/s.exec(submitted);
    if (submitted === '취소') reply = { interruptId, cancel: true };
    else if (intentChange) reply = { interruptId, intentChange: intentChange[1].trim() };
    else if (response.metadata.pendingKind === 'approval') {
      const approved = parseApproval(submitted);
      if (approved !== undefined) reply = { interruptId, approved };
    } else if (response.metadata.pendingKind === 'selection' && /^[1-9]\d*\s*(?:번)?$/.test(submitted)) {
      reply = { interruptId, selection: Number.parseInt(submitted, 10) };
    }
    return reply;
  }
  if (override !== undefined) return override;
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

function AgentThreadSidebar({
  threads,
  activeThreadId,
  loading,
  openMenuId,
  editingThreadId,
  editingTitle,
  onSelect,
  onCreate,
  onToggleMenu,
  onBeginRename,
  onEditingTitleChange,
  onSaveRename,
  onCancelRename,
  onDelete,
}: {
  threads: AgentThread[];
  activeThreadId?: string;
  loading: boolean;
  openMenuId: string | null;
  editingThreadId: string | null;
  editingTitle: string;
  onSelect(threadId: string): void;
  onCreate(): void;
  onToggleMenu(threadId: string): void;
  onBeginRename(thread: AgentThread): void;
  onEditingTitleChange(value: string): void;
  onSaveRename(threadId: string): void;
  onCancelRename(): void;
  onDelete(threadId: string): void;
}) {
  return <aside className="agent-thread-sidebar" aria-label="채팅방">
    <div className="agent-thread-sidebar-header">
      <div>
        <span className="agent-thread-sidebar-kicker">CHAT ROOMS</span>
        <strong>대화 목록</strong>
      </div>
      <button type="button" className="agent-thread-new" onClick={onCreate} disabled={loading}
        aria-label="새 채팅방" title="새 채팅방">+</button>
    </div>
    <div className="agent-thread-list" aria-label="채팅방 목록">
      {threads.length === 0 && <p className="agent-thread-empty">새 질문을 보내면 채팅방이 생겨요.</p>}
      {threads.map((thread) => <div key={thread.threadId}
        className={`agent-thread-item${activeThreadId === thread.threadId ? ' is-active' : ''}`}>
        {editingThreadId === thread.threadId
          ? <form className="agent-thread-rename" onSubmit={(event) => { event.preventDefault(); onSaveRename(thread.threadId); }}>
            <input value={editingTitle} aria-label="채팅방 이름" autoFocus maxLength={40}
              onChange={(event) => onEditingTitleChange(event.target.value)} />
            <div>
              <button type="submit" disabled={!editingTitle.trim() || loading}>저장</button>
              <button type="button" onClick={onCancelRename}>취소</button>
            </div>
          </form>
          : <>
            <button type="button" className="agent-thread-select" aria-label={thread.title} disabled={loading}
              onClick={() => onSelect(thread.threadId)}>
              <span className="agent-thread-title">{thread.title}</span>
              <span className="agent-thread-meta">{thread.messageCount > 0 ? `${thread.messageCount}개 메시지` : '새 채팅'}</span>
            </button>
            <button type="button" className="agent-thread-menu-button" aria-label={`${thread.title} 메뉴`}
              aria-expanded={openMenuId === thread.threadId} onClick={() => onToggleMenu(thread.threadId)}>
              <span aria-hidden="true">•••</span>
            </button>
            {openMenuId === thread.threadId && <div className="agent-thread-menu" role="menu">
              <button type="button" role="menuitem" onClick={() => onBeginRename(thread)}>이름 수정</button>
              <button type="button" role="menuitem" onClick={() => onDelete(thread.threadId)}>채팅방 삭제</button>
            </div>}
          </>}
      </div>)}
    </div>
  </aside>;
}

function exchangesFromMessages(messages: AgentChatMessage[]): AgentExchange[] {
  const exchanges: AgentExchange[] = [];
  for (const message of messages) {
    if (message.role === 'human') {
      exchanges.push({ id: ++exchangeIdSeed, question: message.content });
      continue;
    }
    if (message.role !== 'ai' || exchanges.length === 0) continue;
    const response = responseFromMessage(message);
    if (response) exchanges[exchanges.length - 1].response = response;
  }
  return exchanges;
}

let exchangeIdSeed = 0;

function responseFromMessage(message: AgentChatMessage): AgentResponse | undefined {
  const raw = message.payload;
  if (!raw || typeof raw !== 'object') return undefined;
  const candidate = raw as Partial<AgentResponse>;
  if (typeof candidate.answer !== 'string' || typeof candidate.intent !== 'string') return undefined;
  return {
    intent: candidate.intent as AgentResponse['intent'],
    tool: typeof candidate.tool === 'string' ? candidate.tool : null,
    answer: candidate.answer,
    data: candidate.data ?? null,
    metadata: candidate.metadata && typeof candidate.metadata === 'object' ? candidate.metadata : {},
    status: candidate.metadata?.graphVersion === 'v3'
      ? (isAgentStatus(candidate.status) ? candidate.status : 'error')
      : candidate.status || 'completed',
    threadId: candidate.threadId ?? message.threadId,
    pendingQuestion: candidate.pendingQuestion ?? null,
    toolPlan: candidate.toolPlan ?? null,
    evidence: candidate.evidence ?? [],
  };
}

function upsertThread(threads: AgentThread[], threadId: string, title: string): AgentThread[] {
  const existing = threads.find((thread) => thread.threadId === threadId);
  const now = new Date().toISOString();
  const updated: AgentThread = existing
    ? { ...existing, updatedAt: now, messageCount: existing.messageCount + 2 }
    : {
      threadId,
      title: title.slice(0, 40) || '새 채팅',
      createdAt: now,
      updatedAt: now,
      messageCount: 2,
    };
  return [updated, ...threads.filter((thread) => thread.threadId !== threadId)];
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

function AgentExchangeView({ exchange, followUpDisabled, onFollowUp }: {
  exchange: AgentExchange;
  followUpDisabled: boolean;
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
          role={response.status === 'error' ? 'alert' : isFollowUp ? 'status' : undefined}>{response.answer}</p>
        : exchange.error
          ? <p className="agent-inline-error">{exchange.error}</p>
          : <div className="agent-pending" role="status"><span className="agent-loading-dots" aria-hidden="true">•••</span> Agent가 자료를 확인하고 있어요</div>}
      {response && !isFollowUp && <AgentResult response={response} />}
      {response && isFollowUp && response.status === 'needs_input' && inputSchema && (
        <AgentFieldsForm formId={exchange.id} schema={inputSchema} disabled={followUpDisabled} onSubmit={(value, fields) =>
          onFollowUp(value, response.metadata.graphVersion === 'v3' ? buildV3FieldsResume(value, fields) : fields)} />
      )}
      {response && isFollowUp && <TodoCandidatePicker response={response} disabled={followUpDisabled} onSelect={onFollowUp} />}
      {response?.metadata.graphVersion === 'v3' && isFollowUp && <small>
        취소하려면 “취소”, 요청을 바꾸려면 “요청 변경: 새 요청”을 입력해 주세요.
      </small>}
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

function buildV3FieldsResume(text: string, fields: Record<string, unknown>) {
  // Structured temporal values bypass planner.interpret and go straight to
  // the compiler. Send the whole form as text when any date needs resolving.
  if (['start', 'date', 'due_date'].some((name) => (
    typeof fields[name] === 'string' && !isV3TemporalValue(fields[name], name !== 'start')
  ))) return { text };
  if (typeof fields.period !== 'string') return { fields };
  const weekOffset = new Map([
    ['지난 주', -1], ['이번 주', 0], ['다음 주', 1],
  ]).get(fields.period);
  if (weekOffset !== undefined) {
    return { fields: { ...fields, period: { kind: 'week', weekOffset } } };
  }
  // The graph accepts either text or structured fields. Keep every supplied
  // value in the text so interpretation can resolve an arbitrary period.
  return { text };
}

function isV3TemporalValue(value: string, allowDateOnly: boolean): boolean {
  const day = value.slice(0, 10);
  const parsedDay = new Date(day);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || day.startsWith('0000')
    || Number.isNaN(parsedDay.getTime()) || parsedDay.toISOString().slice(0, 10) !== day) return false;
  if (allowDateOnly && value === day) return true;
  return /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-](?:[01]\d|2[0-3]):?[0-5]\d)$/.test(value);
}

function AgentFieldsForm({ formId, schema, disabled, onSubmit }: {
  formId: number;
  schema: AgentInputSchema;
  disabled: boolean;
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
      {schema.presets.map((preset) => <button key={preset.label} type="button" disabled={disabled}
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
          disabled={disabled}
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
    <button className="agent-fields-submit" type="submit" disabled={disabled}>입력 완료</button>
  </form>;
}

function TodoCandidatePicker({ response, disabled, onSelect }: {
  response: AgentResponse;
  disabled: boolean;
  onSelect(value: string, resume?: unknown): void;
}) {
  const [requeryOpen, setRequeryOpen] = useState(false);
  const [requery, setRequery] = useState('');
  const candidates = getTodoCandidates(response);
  const isV3 = response.metadata.graphVersion === 'v3';
  const isNotice = isV3 && response.metadata.selectionType === 'notice';
  const allowRequery = isV3 && response.status === 'needs_input'
    && response.metadata.pendingKind === 'selection' && response.metadata.allowRequery === true;
  if ((!isNotice && response.metadata.selectionType !== 'todo') || (candidates.length === 0 && !allowRequery)) return null;
  return <section className="agent-todo-candidates" aria-label={isNotice ? '공지 선택지' : 'Todo 선택지'}>
    <p>{candidates.length > 0 ? '후보를 선택해 주세요.' : '다른 검색어로 찾아보세요.'}</p>
    <ol>
      {candidates.map((candidate) => <li key={candidate.choice}>
        <button type="button" disabled={disabled} onClick={() => onSelect(`${candidate.choice}번`,
          isV3 ? { selection: candidate.choice } : undefined)}>
          <span className="agent-todo-candidate-choice" aria-hidden="true">{candidate.choice}</span>
          <span className="agent-todo-candidate-copy">
            <strong>{candidate.title}</strong>
            <span>{candidate.courseName || candidate.subject || '과목 정보 없음'}{!isNotice && ` · ${formatCandidateLocation(candidate)}`}</span>
            {candidate.scheduledDate && <time dateTime={candidate.scheduledDate}>{formatCandidateDateOnly(candidate.scheduledDate)}</time>}
            {candidate.startsAt && <span>{formatTime(candidate.startsAt)}{candidate.endsAt && `–${formatTime(candidate.endsAt)}`}</span>}
            {isNotice && candidate.publishedAt && <time dateTime={candidate.publishedAt}>{formatCandidateDate(candidate.publishedAt)}</time>}
            {!isNotice && candidate.completed !== undefined && <span>{candidate.completed ? '완료' : '미완료'}</span>}
          </span>
        </button>
      </li>)}
    </ol>
    {allowRequery && <>
      <button type="button" disabled={disabled} aria-expanded={requeryOpen} onClick={() => setRequeryOpen((open) => !open)}>
        해당 없음/다시 검색
      </button>
      {requeryOpen && <form className="agent-fields-form" aria-label="후보 다시 검색" onSubmit={(event) => {
        event.preventDefault();
        const query = requery.trim();
        if (query) onSelect(query, { requery: query });
      }}>
        <label className="agent-field">
          <span>새 검색어</span>
          <input value={requery} disabled={disabled} maxLength={1000} required onChange={(event) => setRequery(event.target.value)} />
        </label>
        <button type="submit" className="agent-fields-submit" disabled={disabled || !requery.trim()}>검색</button>
      </form>}
    </>}
  </section>;
}

function getTodoCandidates(response: AgentResponse): AgentTodoCandidate[] {
  const raw = response.metadata.graphVersion === 'v3' ? response.metadata.candidates : response.metadata.candidateOptions;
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
  if (response.metadata.graphVersion === 'v3' && isResultRecord(response.data) && Array.isArray(response.data.results)) {
    return <div className="agent-composite-results">
      {response.data.results.map((result, index) => <V3ToolResult key={index} result={result} />)}
    </div>;
  }
  if ((response.intent === 'notice_list' || response.intent === 'notice_search') && isNoticeData(response.data)) {
    return <NoticeResult data={response.data} />;
  }
  if (response.intent === 'planner_list' && isPlannerData(response.data)) {
    return <PlannerResult data={response.data} />;
  }
  if (response.intent === 'deadline_summary' && isDeadlineResultData(response.data)) {
    return <DeadlineResult data={response.data} />;
  }
  if (response.intent === 'schedule_analysis' && isScheduleAnalysisResultData(response.data)) {
    return <ScheduleAnalysisResult data={response.data} />;
  }
  if (response.intent === 'composite_read' && isCompositeResultData(response.data)) {
    return <CompositeResult data={response.data} />;
  }
  return null;
}

function isResultRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value && typeof value === 'object' && !Array.isArray(value));
}

function V3ToolResult({ result }: { result: unknown }) {
  if (!isResultRecord(result) || !isResultRecord(result.output) || result.error
    || (result.status !== undefined && result.status !== 'succeeded')) return null;
  const output = result.output;
  if (output.error) return null;
  // Use the canonical field for each tool. Aliases, selected entities and raw
  // provenance often duplicate it and must not become extra cards or JSON text.
  switch (result.tool) {
    case 'academic_list':
    case 'academic_search':
    case 'academic_detail':
    case 'course_context': {
      const data = {
        notices: result.tool === 'academic_detail' ? (isResultRecord(output.notice) ? [output.notice] : undefined)
          : result.tool === 'course_context' ? output.notices : output.candidates,
        lastSyncedAt: null,
      };
      return isNoticeData(data) ? <NoticeResult data={data} /> : null;
    }
    case 'planner_query':
      return isPlannerData(output.plannerData) ? <PlannerResult data={output.plannerData} /> : null;
    case 'deadline_summary': {
      const deadlineSummary = {
        deadlines: Array.isArray(output.deadlines) ? output.deadlines.filter(isResultRecord).map((item) => ({
          ...item, deadline: item.dueAt ?? item.deadline ?? item.dueDate,
        })) : undefined,
      };
      return isDeadlineSummary(deadlineSummary) ? <DeadlineResult data={{ deadlineSummary }} /> : null;
    }
    case 'schedule_analysis': {
      const scheduleAnalysis = { conflicts: output.conflicts, freeSlots: output.free_slots };
      return isScheduleAnalysis(scheduleAnalysis) ? <ScheduleAnalysisResult data={{ scheduleAnalysis }} /> : null;
    }
    case 'todo_resolve':
      return Array.isArray(output.candidates)
        ? <PlannerResultGroup label="Todo 조회" items={output.candidates} /> : null;
    case 'sync_status':
      return typeof output.noticeCount === 'number' ? <AnalysisGroup label="동기화 상태" empty="" items={[
        `공지 ${output.noticeCount}개`,
        ...(typeof output.lastSyncedAt === 'string' ? [`마지막 동기화 ${formatDate(output.lastSyncedAt)}`] : []),
      ]} /> : null;
    case 'todo_mutation':
    case 'schedule_mutation': {
      const labels: Record<string, string> = result.tool === 'todo_mutation'
        ? { created: '생성된 Todo', updated: '수정된 Todo', deleted: '삭제된 Todo' }
        : { placed: '배치된 일정', moved: '이동된 일정', resized: '시간 변경된 일정', removed: '배치 해제된 일정' };
      const label = typeof output.status === 'string' ? labels[output.status] : undefined;
      const item = isResultRecord(output.todo) ? output.todo : output.schedule;
      if (!label || !isResultRecord(item) || typeof item.title !== 'string'
        || !['string', 'number'].includes(typeof item.id) || !String(item.id).trim()) return null;
      return <PlannerResultGroup label={label} items={[{ ...item, id: String(item.id), title: item.title }]} />;
    }
    default:
      return null;
  }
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

function DeadlineResult({ data }: { data: AgentDeadlineResultData }) {
  const summary = data.deadlineSummary;
  const items = Array.isArray(summary.deadlines) ? summary.deadlines : [];
  return <section className="agent-result" aria-label="마감 일정">
    <header className="agent-result-header">
      <div><span className="agent-result-kicker">DEADLINES</span><strong>마감 순서</strong></div>
      <span className="agent-result-count">{items.length}개</span>
    </header>
    {items.length === 0 ? <p className="agent-result-empty">마감 일정이 없어요.</p> :
      <ul className="agent-planner-list agent-deadline-list">
        {items.map((item, index) => <DeadlineItem key={item.id || `${item.title}-${index}`} item={item} />)}
      </ul>}
  </section>;
}

function DeadlineItem({ item }: { item: AgentDeadlineItem }) {
  const deadline = item.deadline || item.dueDate || item.startsAt;
  return <li>
    <span className="agent-planner-bullet" aria-hidden="true" />
    <div>
      <strong>{item.title || '제목 없는 일정'}</strong>
      <span>{deadline ? formatDate(deadline) : '마감일 정보 없음'}{item.courseName ? ` · ${item.courseName}` : ''}</span>
    </div>
  </li>;
}

function ScheduleAnalysisResult({ data }: { data: AgentScheduleAnalysisResultData }) {
  const analysis = data.scheduleAnalysis;
  const conflicts = Array.isArray(analysis.conflicts) ? analysis.conflicts : [];
  const freeSlots = Array.isArray(analysis.freeSlots) ? analysis.freeSlots : [];
  return <section className="agent-result" aria-label="일정 분석">
    <header className="agent-result-header">
      <div><span className="agent-result-kicker">SCHEDULE CHECK</span><strong>충돌과 빈 시간</strong></div>
      <span className="agent-result-count">충돌 {conflicts.length} · 빈 시간 {freeSlots.length}</span>
    </header>
    <div className="agent-planner-results agent-analysis-results">
      <AnalysisGroup label="일정 충돌" empty="겹치는 일정이 없어요." items={conflicts.map((item) => formatConflict(item))} />
      <AnalysisGroup label="사용 가능한 시간" empty="조건에 맞는 빈 시간이 없어요." items={freeSlots.map((item) => formatFreeSlot(item))} />
    </div>
  </section>;
}

function AnalysisGroup({ label, empty, items }: { label: string; empty: string; items: string[] }) {
  return <section className="agent-result-group" aria-label={label}>
    <header><strong>{label}</strong><span>{items.length}개</span></header>
    {items.length === 0 ? <p className="agent-result-empty">{empty}</p> :
      <ul className="agent-planner-list">{items.map((item, index) => <li key={`${label}-${index}`}>
        <span className="agent-planner-bullet" aria-hidden="true" /><div><strong>{item}</strong></div>
      </li>)}</ul>}
  </section>;
}

function CompositeResult({ data }: { data: CompositeResultData }) {
  return <div className="agent-composite-results">
    {Array.isArray(data.notices) && <NoticeResult data={{ notices: data.notices, lastSyncedAt: null }} />}
    {isPlannerData(data.planner) && <PlannerResult data={data.planner} />}
    {isDeadlineSummary(data.deadlineSummary) && <DeadlineResult data={{
      planner: isPlannerData(data.planner) ? data.planner : undefined,
      deadlineSummary: data.deadlineSummary,
    }} />}
    {isScheduleAnalysis(data.scheduleAnalysis) && <ScheduleAnalysisResult data={{
      planner: isPlannerData(data.planner) ? data.planner : undefined,
      scheduleAnalysis: data.scheduleAnalysis,
    }} />}
  </div>;
}

function isNoticeData(data: AgentResponse['data']): data is AgentNoticeData {
  return Boolean(data && typeof data === 'object' && 'notices' in data && Array.isArray(data.notices));
}

function isPlannerData(data: unknown): data is AgentPlannerData {
  return Boolean(data && typeof data === 'object' && 'scheduled' in data && 'library' in data
    && Array.isArray(data.scheduled) && Array.isArray(data.library));
}

function isDeadlineSummary(data: unknown): data is AgentDeadlineResultData['deadlineSummary'] {
  return Boolean(data && typeof data === 'object' && Array.isArray((data as { deadlines?: unknown }).deadlines));
}

function isDeadlineResultData(data: AgentResponse['data']): data is AgentDeadlineResultData {
  return Boolean(data && typeof data === 'object' && isDeadlineSummary((data as { deadlineSummary?: unknown }).deadlineSummary));
}

function isScheduleAnalysis(data: unknown): data is AgentScheduleAnalysis {
  return Boolean(data && typeof data === 'object'
    && Array.isArray((data as { conflicts?: unknown }).conflicts)
    && Array.isArray((data as { freeSlots?: unknown }).freeSlots));
}

function isScheduleAnalysisResultData(data: AgentResponse['data']): data is AgentScheduleAnalysisResultData {
  return Boolean(data && typeof data === 'object'
    && isScheduleAnalysis((data as { scheduleAnalysis?: unknown }).scheduleAnalysis));
}

interface CompositeResultData extends Record<string, unknown> {
  notices?: AgentNotice[];
  planner?: AgentPlannerData;
  deadlineSummary?: AgentDeadlineResultData['deadlineSummary'];
  scheduleAnalysis?: AgentScheduleAnalysis;
}

function isCompositeResultData(data: AgentResponse['data']): data is CompositeResultData {
  if (!data || typeof data !== 'object') return false;
  const candidate = data as CompositeResultData;
  return Array.isArray(candidate.notices)
    || isPlannerData(candidate.planner)
    || isDeadlineSummary(candidate.deadlineSummary)
    || isScheduleAnalysis(candidate.scheduleAnalysis);
}

function formatConflict(conflict: { date?: string | null; items?: unknown[]; [key: string]: unknown }): string {
  const items = Array.isArray(conflict.items) ? conflict.items.filter(Boolean).map((item) => {
    if (typeof item === 'string' || typeof item === 'number') return String(item);
    if (item && typeof item === 'object') return String((item as { title?: unknown }).title || (item as { id?: unknown }).id || '일정');
    return '일정';
  }) : [];
  const date = conflict.date ? formatDateOnly(conflict.date) : '';
  return `${date ? `${date} · ` : ''}${items.join(' · ') || '겹치는 일정'}`;
}

function formatFreeSlot(slot: AgentFreeSlot): string {
  const start = slot.start || '';
  const end = slot.end || '';
  const date = slot.date ? `${formatDateOnly(slot.date)} · ` : '';
  const startText = start ? `${formatDate(start)}` : '';
  const endText = end ? formatTime(end) : '';
  return `${date}${startText}${endText ? `–${endText}` : ''}` || '빈 시간';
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

function formatCandidateDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '날짜 정보 없음';
  return new Intl.DateTimeFormat('ko-KR', {
    year: 'numeric', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Seoul',
  }).format(date);
}

function formatCandidateDateOnly(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '날짜 정보 없음';
  return new Intl.DateTimeFormat('ko-KR', {
    year: 'numeric', month: 'numeric', day: 'numeric', timeZone: 'Asia/Seoul',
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
