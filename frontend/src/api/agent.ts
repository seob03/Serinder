export type AgentIntent =
  | 'notice_list'
  | 'notice_search'
  | 'notice_detail'
  | 'planner_list'
  | 'deadline_summary'
  | 'schedule_analysis'
  | 'todo_create'
  | 'todo_update'
  | 'todo_delete'
  | 'schedule_mutation'
  | 'composite_read'
  | 'unsupported';

export type AgentStatus = 'completed' | 'needs_input' | 'awaiting_approval' | 'cancelled' | 'error';

export type AgentFieldType = 'text' | 'date' | 'time' | 'number' | 'textarea';

export interface AgentFieldSpec {
  name: string;
  label: string;
  type: AgentFieldType;
  placeholder?: string;
  defaultValue?: string | number;
  required?: boolean;
  min?: number;
  max?: number;
  step?: number;
}

export interface AgentInputPreset {
  label: string;
  values: Record<string, string | number>;
}

export interface AgentInputSchema {
  type: 'fields';
  fields: AgentFieldSpec[];
  presets?: AgentInputPreset[];
}

export interface AgentNotice {
  id: string;
  courseId: string;
  courseName: string;
  title: string;
  body: string;
  bodyHtml?: string | null;
  author: string;
  publishedAt: string;
  sourceUrl: string;
}

export interface AgentPlannerItem {
  type?: 'IMPORTED_EVENT' | 'PERSONAL_TODO' | string;
  id: string;
  title: string;
  startsAt?: string | null;
  endsAt?: string | null;
  allDay?: boolean;
  completed?: boolean;
  courseName?: string | null;
  scheduledDate?: string | null;
}

export interface AgentNoticeData {
  notices: AgentNotice[];
  lastSyncedAt: string | null;
}

export interface AgentPlannerData {
  scheduled: AgentPlannerItem[];
  library: AgentPlannerItem[];
  from: string;
  to: string;
}

export interface AgentDeadlineItem {
  id?: string | null;
  title: string;
  deadline?: string | null;
  dueDate?: string | null;
  startsAt?: string | null;
  completed?: boolean;
  courseName?: string | null;
}

export interface AgentDeadlineSummary {
  deadlines: AgentDeadlineItem[];
  count?: number;
  from?: string | null;
  to?: string | null;
}

export interface AgentScheduleConflict {
  date?: string | null;
  items?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface AgentFreeSlot {
  start?: string | null;
  end?: string | null;
  date?: string | null;
  [key: string]: unknown;
}

export interface AgentScheduleAnalysis {
  conflicts: AgentScheduleConflict[];
  freeSlots: AgentFreeSlot[];
  [key: string]: unknown;
}

export interface AgentDeadlineResultData {
  planner?: AgentPlannerData;
  deadlineSummary: AgentDeadlineSummary;
}

export interface AgentScheduleAnalysisResultData {
  planner?: AgentPlannerData;
  scheduleAnalysis: AgentScheduleAnalysis;
}

export interface AgentTodoCandidate {
  choice: number;
  title: string;
  subject?: string | null;
  courseName?: string | null;
  folderName?: string | null;
  scheduledDate?: string | null;
  startsAt?: string | null;
  endsAt?: string | null;
  location?: string | null;
  completed?: boolean;
  inLibrary?: boolean;
  publishedAt?: string | null;
  important?: boolean;
  matchType?: string | null;
}

export type AgentResponseData = AgentNoticeData | AgentPlannerData
  | AgentDeadlineResultData | AgentScheduleAnalysisResultData | Record<string, unknown> | null;

export interface AgentToolCall {
  tool: string;
  operation: string;
  args: Record<string, unknown>;
  depends_on?: string[];
}

export interface AgentToolPlan {
  calls: AgentToolCall[];
}

export interface AgentResponse {
  intent: AgentIntent;
  tool: string | null;
  answer: string;
  data: AgentResponseData;
  metadata: Record<string, unknown>;
  status: AgentStatus;
  threadId?: string | null;
  pendingQuestion?: string | null;
  toolPlan?: AgentToolPlan | null;
  evidence?: Array<Record<string, unknown>>;
}

export interface AgentRequestOptions {
  threadId?: string;
  resume?: unknown;
}

export type AgentGraphVersion = 'v1' | 'v2' | 'v3';

export type AgentV3Resume = { interruptId: string } & (
  | { fields: Record<string, unknown> }
  | { selection: number }
  | { requery: string }
  | { approved: boolean }
  | { cancel: true }
  | { intentChange: string }
  | { text: string }
);

export interface AgentThread {
  threadId: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  messageCount: number;
  graphVersion?: AgentGraphVersion;
}

export type AgentChatMessageRole = 'human' | 'ai' | 'tool';

export interface AgentChatMessage {
  id: string;
  threadId: string;
  role: AgentChatMessageRole;
  content: string;
  name?: string | null;
  payload?: unknown;
  createdAt: string;
}

export class AgentRequestError extends Error {
  constructor(
    message: string,
    public readonly code: 'AUTH_REQUIRED' | 'AGENT_UNAVAILABLE' | 'INVALID_RESPONSE' | 'REQUEST_FAILED',
    public readonly status?: number,
  ) {
    super(message);
    this.name = 'AgentRequestError';
  }
}

const DEFAULT_AGENT_URL = 'http://localhost:8200';

export async function askSerinderAgent(
  question: string,
  options: AgentRequestOptions = {},
): Promise<AgentResponse> {
  const normalized = question.trim();
  if (!normalized) {
    throw new AgentRequestError('질문을 입력해 주세요.', 'REQUEST_FAILED');
  }

  const body: Record<string, unknown> = { question: normalized };
  if (options.threadId) body.threadId = options.threadId;
  if (options.resume !== undefined) body.resume = options.resume;

  let response: Response;
  try {
    response = await fetch(new URL('/v1/agent/query', agentBaseUrl()).toString(), {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  } catch (cause) {
    throw new AgentRequestError(
      'Agent 서버에 연결하지 못했어요. Agent가 실행 중인지 확인해 주세요.',
      'AGENT_UNAVAILABLE',
    );
  }

  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      if (typeof window !== 'undefined') window.dispatchEvent(new Event('auth-expired'));
      throw new AgentRequestError('로그인이 만료됐어요. 다시 로그인해 주세요.', 'AUTH_REQUIRED', response.status);
    }
    throw new AgentRequestError('Agent 요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.', 'REQUEST_FAILED', response.status);
  }

  try {
    const result = await response.json() as Partial<AgentResponse>;
    if (!result || typeof result.answer !== 'string' || typeof result.intent !== 'string') {
      throw new Error('invalid agent response');
    }
    if (result.metadata?.graphVersion === 'v3' && !isAgentStatus(result.status)) {
      throw new Error('missing or invalid v3 status');
    }
    return {
      intent: result.intent as AgentIntent,
      tool: typeof result.tool === 'string' ? result.tool : null,
      answer: result.answer,
      data: (result.data as AgentResponseData | undefined) ?? null,
      metadata: result.metadata ?? {},
      status: result.status ?? 'completed',
      threadId: result.threadId ?? null,
      pendingQuestion: result.pendingQuestion ?? null,
      toolPlan: result.toolPlan ?? null,
      evidence: result.evidence ?? [],
    };
  } catch (cause) {
    throw new AgentRequestError('Agent 응답 형식이 올바르지 않아요.', 'INVALID_RESPONSE');
  }
}

/** 채팅방 목록을 계정별로 읽는다. 대화 본문과 분리해 새로고침에도 방을 복원한다. */
export async function listAgentThreads(): Promise<AgentThread[]> {
  const result = await requestAgentJson<unknown>('/v1/agent/threads', { method: 'GET' });
  if (!Array.isArray(result)) throw new AgentRequestError('채팅방 목록 형식이 올바르지 않아요.', 'INVALID_RESPONSE');
  return result.filter(isAgentThread);
}

/** 독립적인 threadId를 가진 새 채팅방을 만든다. */
export async function createAgentThread(title?: string, graphVersion?: AgentGraphVersion): Promise<AgentThread> {
  const body: { title?: string; graphVersion?: AgentGraphVersion } = {};
  if (title?.trim()) body.title = title.trim();
  if (graphVersion) body.graphVersion = graphVersion;
  const result = await requestAgentJson<unknown>('/v1/agent/threads', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!isAgentThread(result)) throw new AgentRequestError('채팅방 응답 형식이 올바르지 않아요.', 'INVALID_RESPONSE');
  return result;
}

export function isAgentStatus(value: unknown): value is AgentStatus {
  return typeof value === 'string'
    && ['completed', 'needs_input', 'awaiting_approval', 'cancelled', 'error'].includes(value);
}

/** 채팅방 제목을 수정한다. */
export async function renameAgentThread(threadId: string, title: string): Promise<AgentThread> {
  const normalized = threadId.trim();
  const nextTitle = title.trim();
  if (!normalized || !nextTitle) {
    throw new AgentRequestError('채팅방 이름을 입력해 주세요.', 'REQUEST_FAILED');
  }
  const result = await requestAgentJson<unknown>(
    `/v1/agent/threads/${encodeURIComponent(normalized)}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: nextTitle }),
    },
  );
  if (!isAgentThread(result)) throw new AgentRequestError('채팅방 응답 형식이 올바르지 않아요.', 'INVALID_RESPONSE');
  return result;
}

/** 채팅방과 그 방의 메시지를 삭제한다. */
export async function deleteAgentThread(threadId: string): Promise<void> {
  const normalized = threadId.trim();
  if (!normalized) throw new AgentRequestError('채팅방을 선택해 주세요.', 'REQUEST_FAILED');
  await requestAgentVoid(`/v1/agent/threads/${encodeURIComponent(normalized)}`, { method: 'DELETE' });
}

/** 선택한 방의 Human/Tool/AI 메시지를 시간순으로 복원한다. */
export async function getAgentThreadMessages(threadId: string): Promise<AgentChatMessage[]> {
  const normalized = threadId.trim();
  if (!normalized) throw new AgentRequestError('채팅방을 선택해 주세요.', 'REQUEST_FAILED');
  const result = await requestAgentJson<unknown>(
    `/v1/agent/threads/${encodeURIComponent(normalized)}/messages`,
    { method: 'GET' },
  );
  if (!Array.isArray(result)) throw new AgentRequestError('대화 기록 형식이 올바르지 않아요.', 'INVALID_RESPONSE');
  return result.filter(isAgentChatMessage);
}

async function requestAgentJson<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(new URL(path, agentBaseUrl()).toString(), {
      credentials: 'include',
      ...init,
    });
  } catch {
    throw new AgentRequestError(
      'Agent 서버에 연결하지 못했어요. Agent가 실행 중인지 확인해 주세요.',
      'AGENT_UNAVAILABLE',
    );
  }
  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      if (typeof window !== 'undefined') window.dispatchEvent(new Event('auth-expired'));
      throw new AgentRequestError('로그인이 만료됐어요. 다시 로그인해 주세요.', 'AUTH_REQUIRED', response.status);
    }
    throw new AgentRequestError('채팅방 요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.', 'REQUEST_FAILED', response.status);
  }
  try {
    if (response.status === 204) return undefined as T;
    const text = await response.text();
    if (!text.trim()) return undefined as T;
    return JSON.parse(text) as T;
  } catch {
    throw new AgentRequestError('Agent 응답 형식이 올바르지 않아요.', 'INVALID_RESPONSE');
  }
}

async function requestAgentVoid(path: string, init: RequestInit): Promise<void> {
  let response: Response;
  try {
    response = await fetch(new URL(path, agentBaseUrl()).toString(), {
      credentials: 'include',
      ...init,
    });
  } catch {
    throw new AgentRequestError(
      'Agent 서버에 연결하지 못했어요. Agent가 실행 중인지 확인해 주세요.',
      'AGENT_UNAVAILABLE',
    );
  }
  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      if (typeof window !== 'undefined') window.dispatchEvent(new Event('auth-expired'));
      throw new AgentRequestError('로그인이 만료됐어요. 다시 로그인해 주세요.', 'AUTH_REQUIRED', response.status);
    }
    throw new AgentRequestError('채팅방 요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.', 'REQUEST_FAILED', response.status);
  }
}

function isAgentThread(value: unknown): value is AgentThread {
  if (!value || typeof value !== 'object') return false;
  const item = value as Partial<AgentThread>;
  return typeof item.threadId === 'string'
    && typeof item.title === 'string'
    && typeof item.createdAt === 'string'
    && typeof item.updatedAt === 'string'
    && typeof item.messageCount === 'number';
}

function isAgentChatMessage(value: unknown): value is AgentChatMessage {
  if (!value || typeof value !== 'object') return false;
  const item = value as Partial<AgentChatMessage>;
  return typeof item.id === 'string'
    && typeof item.threadId === 'string'
    && (item.role === 'human' || item.role === 'ai' || item.role === 'tool')
    && typeof item.content === 'string'
    && typeof item.createdAt === 'string';
}

function agentBaseUrl(): string {
  const configured = import.meta.env.VITE_AGENT_API_URL?.trim();
  if (configured) return configured;

  // Keep the browser's loopback hostname so the Java session cookie can be
  // forwarded to the Agent when the app is opened via either localhost or
  // 127.0.0.1.
  if (typeof window !== 'undefined'
    && (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')) {
    return `http://${window.location.hostname}:8200`;
  }
  return DEFAULT_AGENT_URL;
}
