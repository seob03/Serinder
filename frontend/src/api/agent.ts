export type AgentIntent = 'notice_list' | 'planner_list' | 'unsupported';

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

export type AgentResponseData = AgentNoticeData | AgentPlannerData | null;

export interface AgentResponse {
  intent: AgentIntent;
  tool: string | null;
  answer: string;
  data: AgentResponseData;
  metadata: Record<string, unknown>;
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

export async function askSerinderAgent(question: string): Promise<AgentResponse> {
  const normalized = question.trim();
  if (!normalized) {
    throw new AgentRequestError('질문을 입력해 주세요.', 'REQUEST_FAILED');
  }

  let response: Response;
  try {
    response = await fetch(new URL('/v1/agent/query', agentBaseUrl()).toString(), {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: normalized }),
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
