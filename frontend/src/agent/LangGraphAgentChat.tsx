import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  askSerinderAgent,
  AgentRequestError,
  type AgentNotice,
  type AgentPlannerItem,
  type AgentResponse,
  type AgentNoticeData,
  type AgentPlannerData,
} from '../api/agent';

const QUICK_PROMPTS = [
  '현재 공지 목록 보여줘',
  '이번 주 시간표와 Todo 보여줘',
];

interface AgentExchange {
  question: string;
  response: AgentResponse;
}

export function LangGraphAgentChat() {
  const [question, setQuestion] = useState('');
  const [exchanges, setExchanges] = useState<AgentExchange[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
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

  async function sendQuestion(value: string) {
    const submitted = value.trim();
    if (!submitted || loading) return;
    const generation = ++requestGeneration.current;
    setLoading(true);
    setError('');
    try {
      const response = await askSerinderAgent(submitted);
      if (generation !== requestGeneration.current) return;
      setExchanges((current) => [...current, { question: submitted, response }]);
      setQuestion('');
    } catch (cause) {
      if (generation !== requestGeneration.current) return;
      setError(cause instanceof AgentRequestError
        ? cause.message
        : '답변을 가져오지 못했어요. 다시 시도해 주세요.');
    } finally {
      if (generation === requestGeneration.current) setLoading(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void sendQuestion(question);
  }

  return <div className="agent-chat" aria-busy={loading}>
    <header className="agent-chat-header">
      <div className="agent-chat-identity">
        <span className="agent-avatar" aria-hidden="true">✦</span>
        <div>
          <strong>LangGraph Agent</strong>
          <span>공지·시간표·Todo 조회</span>
        </div>
      </div>
      <span className="agent-chat-status"><span aria-hidden="true" /> 실시간 조회</span>
    </header>

    <div className="agent-conversation" ref={conversationRef} aria-live="polite">
      {exchanges.length === 0 && !loading && <EmptyState onPrompt={(prompt) => void sendQuestion(prompt)} />}
      {exchanges.map((exchange, index) => <AgentExchangeView key={`${exchange.question}-${index}`} exchange={exchange} />)}
      {loading && <div className="agent-loading" role="status"><span className="agent-loading-dots" aria-hidden="true">•••</span> Agent가 자료를 확인하고 있어요</div>}
    </div>

    <form className="agent-composer" onSubmit={submit}>
      <label htmlFor="serinder-agent-question">Serinder AI 질문</label>
      <div className="agent-composer-row">
        <textarea id="serinder-agent-question" value={question} maxLength={1000} rows={2}
          placeholder="공지나 시간표에 대해 질문해 보세요"
          onChange={(event) => setQuestion(event.target.value)} />
        <button className="primary-button" type="submit" disabled={!question.trim() || loading}>
          {loading ? '조회 중…' : '질문 보내기'}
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

function AgentExchangeView({ exchange }: { exchange: AgentExchange }) {
  return <article className="agent-exchange">
    <div className="agent-message agent-user-message">
      <div className="agent-message-meta"><span>나</span><span>질문</span></div>
      <p>{exchange.question}</p>
    </div>
    <div className="agent-message agent-assistant-message">
      <div className="agent-message-meta">
        <span className="agent-message-agent"><span className="agent-mini-avatar" aria-hidden="true">✦</span>Serinder AI</span>
        <span className="agent-intent-label">{labelForIntent(exchange.response.intent)}</span>
      </div>
      <p className="agent-answer">{exchange.response.answer}</p>
      <AgentResult response={exchange.response} />
    </div>
  </article>;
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
        {items.map((item) => <li key={`${item.type ?? 'item'}-${item.id}`}>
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

function labelForIntent(intent: AgentResponse['intent']): string {
  if (intent === 'notice_list') return '공지 조회';
  if (intent === 'planner_list') return '일정 조회';
  return '안내';
}

function formatPlannerItem(item: AgentPlannerItem): string {
  const date = item.scheduledDate || item.startsAt;
  if (!date) return item.courseName || '날짜 정보 없음';
  if (item.allDay) return `${formatDateOnly(date)}${item.courseName ? ` · ${item.courseName}` : ''}`;
  const start = formatTime(item.startsAt);
  const end = formatTime(item.endsAt);
  const time = start ? `${start}${end ? `–${end}` : ''}` : '';
  return `${formatDateOnly(date)}${time ? ` · ${time}` : ''}${item.courseName ? ` · ${item.courseName}` : ''}`;
}

function formatPeriod(from: string, to: string): string {
  if (!from || !to) return '조회 기간';
  return `${formatDateOnly(from)}–${formatDateOnly(to)}`;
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
