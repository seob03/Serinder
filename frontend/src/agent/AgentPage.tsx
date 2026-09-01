import type { ReactNode } from 'react';
import { LangGraphAgentChat } from './LangGraphAgentChat';
import { ContextHelp } from '../shell/ContextHelp';

export function AgentPage({ railControl }: { railControl?: ReactNode } = {}) {
  return <div className="workspace-layout agent-workspace">
    <aside className="workspace-context-panel agent-context" aria-label="AI 작업 안내">
      {railControl}
      <header className="context-panel-header">
        <div className="context-eyebrow-row">
          <p className="eyebrow">AI WORKSPACE</p>
          <ContextHelp id="agent-context-tooltip" label="Serinder AI 안내">
            질문을 분류한 뒤 필요한 조회 도구만 실행해요.
          </ContextHelp>
        </div>
        <h2>Serinder AI</h2>
        <p className="agent-context-intro">공지와 시간표·Todo를 한 곳에서 확인하세요.</p>
      </header>

      <section className="agent-context-status" aria-label="Agent 상태">
        <span className="agent-status-dot" aria-hidden="true" />
        <div><strong>실시간 조회</strong><p>현재 로그인한 계정의 데이터를 읽어요.</p></div>
      </section>

      <div className="context-divider" />
      <section className="agent-context-capabilities" aria-label="사용 가능한 조회">
        <h3>할 수 있는 일</h3>
        <div className="agent-capability-item"><span aria-hidden="true">▤</span><div><strong>공지 목록</strong><p>동기화된 eCampus 공지</p></div></div>
        <div className="agent-capability-item"><span aria-hidden="true">□</span><div><strong>시간표와 Todo</strong><p>이번 주 일정과 미배치 항목</p></div></div>
      </section>
    </aside>

    <main className="workspace-main agent-main">
      <header className="workspace-page-header agent-page-header">
        <div>
          <p className="eyebrow">LANGGRAPH AGENT</p>
          <h1>Serinder AI</h1>
          <p>공지·시간표·Todo를 질문하면 필요한 데이터만 골라서 보여드려요.</p>
        </div>
        <span className="status-badge is-live">실시간 조회</span>
      </header>
      <section className="agent-chat-surface" aria-label="LangGraph Agent">
        <LangGraphAgentChat />
      </section>
    </main>
  </div>;
}
