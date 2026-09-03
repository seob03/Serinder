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
  important?: boolean;
  matchType?: string | null;
}

export type AgentResponseData = AgentNoticeData | AgentPlannerData | Record<string, unknown> | null;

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
