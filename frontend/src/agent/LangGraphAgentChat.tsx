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

type AgentEngine = 'v3' | 'v4';

interface AgentComparisonOutcome {
  response?: AgentResponse;
  error?: string;
  durationMs?: number;
}

interface AgentComparison {
  comparisonId: string;
  outcomes: Record<AgentEngine, AgentComparisonOutcome>;
}

interface AgentExchange {
  id: number;
  question: string;
  response?: AgentResponse;
  error?: string;
  comparison?: AgentComparison;
}

const AGENT_ENGINE_STORAGE_KEY = 'serinder-agent-engine';
const COMPARISON_TIMEOUT_MS = 60_000;
const AGENT_STATUS_LABEL: Record<AgentResponse['status'], string> = {
  completed: '완료',
  needs_input: '입력 필요',
  awaiting_approval: '승인 대기',
  cancelled: '취소됨',
  error: '오류',
};

export function LangGraphAgentChat({ threadSidebarMount }: {
  threadSidebarMount?: HTMLElement | null;
} = {}) {
  const [question, setQuestion] = useState('');
  const [engine, setEngine] = useState<AgentEngine>(() => (
    typeof window !== 'undefined' && window.localStorage.getItem(AGENT_ENGINE_STORAGE_KEY) === 'v4' ? 'v4' : 'v3'
  ));
  const [exchanges, setExchanges] = useState<AgentExchange[]>([]);
  const [loading, setLoading] = useState(false);
  const [comparisonLoading, setComparisonLoading] = useState(false);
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
  const comparisonLoadingRef = useRef(false);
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
      && !isComparisonResponse(response)
      && (response.status === 'needs_input' || response.status === 'awaiting_approval'));
  }

  async function sendQuestion(value: string, resumeOverride?: unknown, sourceResponse?: AgentResponse) {
    const submitted = value.trim();
    if (!submitted || loadingRef.current || roomLoading) return;
    if (sourceResponse && !isActiveFollowUp(sourceResponse)) return;
    const latestResponse = sourceResponse ?? activeResponseRef.current;
    if (!sourceResponse && isPendingComparisonResponse(latestResponse)) {
      setError('비교 실행으로 생성된 변경 요청은 승인할 수 없어요. 새 채팅방에서 요청해 주세요.');
      return;
    }
    const options: AgentRequestOptions = {
      threadId: threadIdRef.current,
      ...(engine === 'v4' ? { engine } : {}),
    };
    try {
      // In v4 the composer always starts a new request. Only an active
      // response's follow-up control may resume its interrupt.
      const resume = engine === 'v4' && !sourceResponse
        ? undefined : buildResume(latestResponse, submitted, resumeOverride);
      if (resume !== undefined) options.resume = resume;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '입력 요청을 확인하지 못했어요.');
      return;
    }
    const generation = ++requestGeneration.current;
    const exchangeId = ++exchangeSequence.current;

    loadingRef.current = true;
    hasSentRef.current = true;
    setLoading(true);
    setError('');
    setExchanges((current) => [...current, { id: exchangeId, question: submitted }]);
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
        exchange.id === exchangeId ? { ...exchange, response } : exchange
      )));
    } catch (cause) {
      if (generation !== requestGeneration.current) return;
      const message = cause instanceof AgentRequestError
        ? cause.message
        : '답변을 가져오지 못했어요. 다시 시도해 주세요.';
      setExchanges((current) => current.map((exchange) => (
        exchange.id === exchangeId ? { ...exchange, error: message } : exchange
      )));
      setError(message);
    } finally {
      if (generation === requestGeneration.current) {
        loadingRef.current = false;
        setLoading(false);
      }
    }
  }

  async function sendComparison(value: string) {
    const submitted = value.trim();
    if (!submitted || loadingRef.current || roomLoading) return;
    const generation = ++requestGeneration.current;
    const exchangeId = ++exchangeSequence.current;
    const comparisonId = crypto.randomUUID();
    const pendingComparison: AgentComparison = {
      comparisonId,
      outcomes: { v3: {}, v4: {} },
    };

    loadingRef.current = true;
    comparisonLoadingRef.current = true;
    hasSentRef.current = true;
    threadIdRef.current = undefined;
    activeResponseRef.current = undefined;
    setActiveThreadId(undefined);
    setLoading(true);
    setComparisonLoading(true);
    setError('');
    setExchanges([{ id: exchangeId, question: submitted, comparison: pendingComparison }]);
    setQuestion('');

    const runEngine = async (targetEngine: AgentEngine): Promise<AgentComparisonOutcome> => {
      const startedAt = performance.now();
      const controller = new AbortController();
      const timeout = window.setTimeout(() => controller.abort(), COMPARISON_TIMEOUT_MS);
      try {
        const response = await askSerinderAgent(submitted, {
          engine: targetEngine,
          comparisonId,
          signal: controller.signal,
        });
        return { response, durationMs: performance.now() - startedAt };
      } catch (cause) {
        return {
          error: controller.signal.aborted
            ? '60초 안에 응답하지 않아 비교를 중단했어요.'
            : cause instanceof AgentRequestError
            ? cause.message
            : '답변을 가져오지 못했어요. 다시 시도해 주세요.',
          durationMs: performance.now() - startedAt,
        };
      } finally {
        window.clearTimeout(timeout);
      }
    };

    const settle = async (targetEngine: AgentEngine) => {
      const outcome = await runEngine(targetEngine);
      if (generation === requestGeneration.current) {
        setExchanges((current) => current.map((exchange) => {
          if (exchange.id !== exchangeId || !exchange.comparison) return exchange;
          return {
            ...exchange,
            comparison: {
              ...exchange.comparison,
              outcomes: { ...exchange.comparison.outcomes, [targetEngine]: outcome },
            },
          };
        }));
      }
      return outcome;
    };

    try {
      const [v3, v4] = await Promise.all([settle('v3'), settle('v4')]);
      if (generation !== requestGeneration.current) return;
      setThreads((current) => {
        let updated = current;
        for (const targetEngine of ['v3', 'v4'] as const) {
          const threadId = ({ v3, v4 })[targetEngine].response?.threadId;
          if (threadId) updated = upsertThread(updated, threadId, `[${targetEngine}] ${submitted}`);
        }
        return updated;
      });
    } finally {
      if (generation === requestGeneration.current) {
        loadingRef.current = false;
        comparisonLoadingRef.current = false;
        setLoading(false);
        setComparisonLoading(false);
      }
    }
  }

  async function hydrateRooms() {
    const generation = requestGeneration.current;
    setRoomLoading(true);
    try {
      const loaded = await listAgentThreads();
      if (generation !== requestGeneration.current || loadingRef.current || hasSentRef.current) return;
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
    if (comparisonLoadingRef.current) return;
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
      exchangeSequence.current = restored.length;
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
      exchangeSequence.current = 0;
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

  function selectEngine(next: AgentEngine) {
    if (next === engine || loadingRef.current) return;
    requestGeneration.current += 1;
    threadIdRef.current = undefined;
    activeResponseRef.current = undefined;
    loadingRef.current = false;
    hasSentRef.current = false;
    setLoading(false);
    setActiveThreadId(undefined);
    setExchanges([]);
    exchangeSequence.current = 0;
    setError('');
    setEngine(next);
    window.localStorage.setItem(AGENT_ENGINE_STORAGE_KEY, next);
  }

  const threadSidebar = <AgentThreadSidebar
    threads={threads}
    activeThreadId={activeThreadId}
    loading={roomLoading || comparisonLoading}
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
        <div className="agent-engine-toolbar">
          <span>테스트 엔진</span>
          <div className="agent-engine-switch" role="radiogroup" aria-label="Agent 엔진 선택">
            {(['v3', 'v4'] as const).map((value) => <label key={value}
              className={engine === value ? 'is-selected' : ''}>
              <input type="radio" name="agent-engine" value={value} checked={engine === value}
                disabled={loading} onChange={() => selectEngine(value)} />
              {value}
            </label>)}
          </div>
        </div>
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
        <button className="agent-compare-button" type="button"
          disabled={!question.trim() || loading || roomLoading}
          onClick={() => void sendComparison(question)}>v3/v4 비교 실행</button>
        <span>비교 실행은 변경을 승인하지 않습니다.</span>
        <span>{question.length}/1000</span>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
        </form>
    </div>
  </div>;
}

function buildResume(response: AgentResponse | undefined, submitted: string, override?: unknown): unknown {
  if (!response?.threadId || !['needs_input', 'awaiting_approval'].includes(response.status)) return undefined;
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
    const approval = parseApproval(submitted);
    if (approval !== undefined) reply = { interruptId, approved: approval };
  } else if (response.metadata.pendingKind === 'selection' && /^[1-9]\d*\s*(?:번)?$/.test(submitted)) {
    reply = { interruptId, selection: Number.parseInt(submitted, 10) };
  }
  return reply;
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
      exchanges.push({ id: exchanges.length + 1, question: message.content });
      continue;
    }
    if (message.role !== 'ai' || exchanges.length === 0) continue;
    const response = responseFromMessage(message);
    if (response) exchanges[exchanges.length - 1].response = response;
  }
  return exchanges;
}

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
    status: isAgentStatus(candidate.status) ? candidate.status : 'error',
    threadId: candidate.threadId ?? message.threadId,
    pendingQuestion: candidate.pendingQuestion ?? null,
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

function ApprovalActions({ disabled, onSubmit }: {
  disabled: boolean;
  onSubmit(value: string, resume: unknown): void;
}) {
  return <div className="agent-approval-actions" role="group" aria-label="변경 승인">
    <button type="button" className="agent-approval-approve" disabled={disabled}
      onClick={() => onSubmit('승인', { approved: true })}>승인</button>
    <button type="button" className="agent-approval-cancel" disabled={disabled}
      onClick={() => onSubmit('취소', { cancel: true })}>취소</button>
  </div>;
}

function AgentExchangeView({ exchange, followUpDisabled, onFollowUp }: {
  exchange: AgentExchange;
  followUpDisabled: boolean;
  onFollowUp(value: string, resume?: unknown): void;
}) {
  if (exchange.comparison) {
    return <ComparisonExchangeView question={exchange.question} comparison={exchange.comparison} />;
  }
  const response = exchange.response;
  const isFollowUp = response?.status === 'needs_input' || response?.status === 'awaiting_approval';
  const comparisonPending = isPendingComparisonResponse(response);
  const actionableFollowUp = isFollowUp && !comparisonPending;
  const inputSchema = response ? getInputSchema(response) : null;
  return <article className="agent-exchange">
    <div className="agent-message agent-user-message">
      <p>{exchange.question}</p>
    </div>
    <div className="agent-message agent-assistant-message">
      <div className="agent-message-meta">
        <span className="agent-message-agent"><span className="agent-mini-avatar" aria-hidden="true">✦</span>Serinder AI</span>
        {(response?.metadata.graphVersion === 'v3' || response?.metadata.graphVersion === 'v4')
          && <span className="agent-engine-badge">{response.metadata.graphVersion} 엔진</span>}
      </div>
      {response
        ? <p className={isFollowUp ? 'agent-answer agent-follow-up' : 'agent-answer'}
          role={response.status === 'error' ? 'alert' : isFollowUp ? 'status' : undefined}>{response.answer}</p>
        : exchange.error
          ? <p className="agent-inline-error">{exchange.error}</p>
          : <div className="agent-pending" role="status"><span className="agent-loading-dots" aria-hidden="true">•••</span> Agent가 자료를 확인하고 있어요</div>}
      {response && !isFollowUp && <AgentResult response={response} />}
      {comparisonPending && <p className="agent-comparison-warning">변경 요청은 비교 실행에서 승인할 수 없어요.</p>}
      {response && actionableFollowUp && response.status === 'needs_input' && inputSchema && (
        <AgentFieldsForm formId={exchange.id} schema={inputSchema} disabled={followUpDisabled} onSubmit={(value, fields) =>
          onFollowUp(value, buildV3FieldsResume(value, fields))} />
      )}
      {response && actionableFollowUp && <TodoCandidatePicker response={response} disabled={followUpDisabled} onSelect={onFollowUp} />}
      {response && actionableFollowUp && response.status === 'awaiting_approval' && (
        <ApprovalActions disabled={followUpDisabled} onSubmit={onFollowUp} />
      )}
    </div>
  </article>;
}

function ComparisonExchangeView({ question, comparison }: {
  question: string;
  comparison: AgentComparison;
}) {
  return <article className="agent-exchange agent-comparison-exchange">
    <div className="agent-message agent-user-message"><p>{question}</p></div>
    <div className="agent-comparison-grid">
      {(['v3', 'v4'] as const).map((targetEngine) => {
        const outcome = comparison.outcomes[targetEngine];
        const response = outcome.response;
        const needsApproval = response?.status === 'needs_input' || response?.status === 'awaiting_approval';
        return <section className="agent-comparison-card" role="region"
          aria-label={`${targetEngine} 비교 결과`} key={targetEngine}>
          <header>
            <strong>{targetEngine}</strong>
            <div className="agent-comparison-summary">
              {response && <span className={`agent-status-badge is-${response.status}`}>{AGENT_STATUS_LABEL[response.status]}</span>}
              {outcome.durationMs !== undefined && <span>{Math.round(outcome.durationMs)}ms</span>}
            </div>
          </header>
          {response ? <>
            <p className="agent-answer">{response.answer}</p>
            {needsApproval
              ? <p className="agent-comparison-warning">변경 요청은 비교 실행에서 승인할 수 없어요.</p>
              : response.status === 'completed' ? <AgentResult response={response} /> : null}
          </> : outcome.error
            ? <p className="agent-inline-error">{outcome.error}</p>
            : <div className="agent-pending" role="status">비교 중…</div>}
        </section>;
      })}
    </div>
  </article>;
}

function isComparisonResponse(response: AgentResponse | undefined): boolean {
  return typeof response?.metadata.comparisonId === 'string' && Boolean(response.metadata.comparisonId);
}

function isPendingComparisonResponse(response: AgentResponse | undefined): boolean {
  return Boolean(isComparisonResponse(response)
    && (response?.status === 'needs_input' || response?.status === 'awaiting_approval'));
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
      && ['text', 'date', 'time', 'number', 'textarea', 'select'].includes((field as AgentFieldSpec).type),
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
        {field.type === 'select' ? <select
          id={`agent-field-${formId}-${field.name}`}
          name={field.name}
          aria-label={field.label}
          disabled={disabled}
          value={values[field.name] || ''}
          required={field.required !== false}
          onChange={(event) => setValues((current) => ({ ...current, [field.name]: event.target.value }))}
        >
          <option value="">선택해 주세요</option>
          {(field.options || []).map((option) => <option key={option} value={option}>{option}</option>)}
        </select> : field.type === 'textarea' ? <textarea
          id={`agent-field-${formId}-${field.name}`}
          name={field.name}
          aria-label={field.label}
          disabled={disabled}
          value={values[field.name] || ''}
          placeholder={field.placeholder}
          required={field.required !== false}
          onChange={(event) => setValues((current) => ({ ...current, [field.name]: event.target.value }))}
        /> : <input
          id={`agent-field-${formId}-${field.name}`}
          name={field.name}
          aria-label={field.label}
          disabled={disabled}
          type={field.type}
          value={values[field.name] || ''}
          placeholder={field.placeholder}
          required={field.required !== false}
          min={field.min}
          max={field.max}
          step={field.step}
          onChange={(event) => setValues((current) => ({ ...current, [field.name]: event.target.value }))}
        />}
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
  const isNotice = response.metadata.selectionType === 'notice';
  const allowRequery = response.status === 'needs_input'
    && response.metadata.pendingKind === 'selection' && response.metadata.allowRequery === true;
  if ((!isNotice && response.metadata.selectionType !== 'todo') || (candidates.length === 0 && !allowRequery)) return null;
  return <section className="agent-todo-candidates" aria-label={isNotice ? '공지 선택지' : 'Todo 선택지'}>
    <p>{candidates.length > 0 ? '후보를 선택해 주세요.' : '다른 검색어로 찾아보세요.'}</p>
    <ol>
      {candidates.map((candidate) => <li key={candidate.choice}>
        <button type="button" disabled={disabled} onClick={() => onSelect(`${candidate.choice}번`,
          { selection: candidate.choice })}>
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
  const raw = response.metadata.candidates;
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
  if (response.metadata.graphVersion === 'v4' && isResultRecord(response.data)
    && Array.isArray(response.data.sections)) {
    return <div className="agent-composite-results">
      {response.data.sections.filter(isResultRecord).map((section, index) => {
        const items = Array.isArray(section.items) ? section.items.filter(isResultRecord) : [];
        const label = section.kind === 'notices' ? '공지' : section.kind === 'schedule' ? '시간표 일정' : 'Todo';
        return <section className="agent-result-group" aria-label={label} key={`${String(section.kind)}-${index}`}>
          <header><strong>{label}</strong><span>{items.length}개</span></header>
          <ul className="agent-planner-list">{items.map((item, itemIndex) => <li key={`${String(item.title)}-${itemIndex}`}>
            <span className="agent-planner-bullet" aria-hidden="true" />
            <div><strong>{String(item.title || '제목 없음')}</strong><span>{[
              item.date, item.start && item.end ? `${item.start}–${item.end}` : item.start, item.course_name,
            ].filter(Boolean).join(' · ')}</span></div>
          </li>)}</ul>
        </section>;
      })}
    </div>;
  }
  if (isResultRecord(response.data) && Array.isArray(response.data.results)) {
    const scheduledIds = new Set(response.data.results.flatMap((result) => {
      if (!isResultRecord(result) || result.tool !== 'schedule_mutation' || !isResultRecord(result.output)
        || result.error || (result.status !== undefined && result.status !== 'succeeded')
        || !['placed', 'moved', 'resized'].includes(String(result.output.status))) return [];
      const item = isResultRecord(result.output.todo) ? result.output.todo : result.output.schedule;
      return isResultRecord(item) && ['string', 'number'].includes(typeof item.id) ? [String(item.id)] : [];
    }));
    const results = response.data.results.filter((result) => {
      if (!isResultRecord(result) || result.tool !== 'todo_mutation' || !isResultRecord(result.output)
        || result.output.status !== 'created' || !isResultRecord(result.output.todo)) return true;
      return !scheduledIds.has(String(result.output.todo.id));
    });
    return <div className="agent-composite-results">
      {results.map((result, index) => <V3ToolResult key={index} result={result} />)}
    </div>;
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
      <PlannerResultGroup label="보관함" items={data.library} />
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
  const confirmedTodoPlacement = item.type === 'PERSONAL_TODO' && Boolean(
    item.scheduledDate && item.startsAt && item.endsAt,
  );
  if (item.allDay && !confirmedTodoPlacement) {
    return formatDateOnly(date) + (item.courseName ? ' · ' + item.courseName : '');
  }
  const start = formatTime(item.startsAt);
  const endTime = formatTime(item.endsAt);
  const end = endTime && item.startsAt && item.endsAt
    && formatDateOnly(item.startsAt) !== formatDateOnly(item.endsAt)
    ? `${formatDateOnly(item.endsAt)} ${endTime}`
    : endTime;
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
