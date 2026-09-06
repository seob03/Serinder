import { useState, type ReactNode } from 'react';
import { LangGraphAgentChat } from './LangGraphAgentChat';
import { ContextHelp } from '../shell/ContextHelp';

export function AgentPage({ railControl }: { railControl?: ReactNode } = {}) {
  const [threadSidebarMount, setThreadSidebarMount] = useState<HTMLDivElement | null>(null);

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

      <div id="agent-thread-sidebar-mount" ref={setThreadSidebarMount} className="agent-thread-sidebar-mount" />

      <div className="context-divider" />
      <section className="agent-context-capabilities" aria-label="사용 가능한 조회">
        <h3>할 수 있는 일</h3>
        <div className="agent-capability-item"><span aria-hidden="true">▤</span><div><strong>공지 목록</strong><p>동기화된 eCampus 공지</p></div></div>
        <div className="agent-capability-item"><span aria-hidden="true">□</span><div><strong>시간표와 Todo</strong><p>이번 주 일정과 미배치 항목</p></div></div>
      </section>
    </aside>

    <main className="workspace-main agent-main">
      <section className="agent-chat-surface" aria-label="Serinder AI 채팅">
        <LangGraphAgentChat threadSidebarMount={threadSidebarMount} />
      </section>
    </main>
  </div>;
}
