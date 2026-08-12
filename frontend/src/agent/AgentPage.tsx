import { useState, type ReactNode } from 'react';
import { SerinderAiChat } from '../ai/SerinderAiChat';
import { ContextHelp } from '../shell/ContextHelp';

type AiMode = 'rag' | 'planner';

const MOCK_COURSES = ['운영체제', '소프트웨어공학', 'LEARNING-01', '폭력예방교육'];

interface PlanPreview {
  courses: string[];
  request: string;
}

export function AgentPage({ railControl }: { railControl?: ReactNode } = {}) {
  const [mode, setMode] = useState<AiMode>('rag');
  const [selectedCourses, setSelectedCourses] = useState<string[]>([]);
  const [request, setRequest] = useState('');
  const [preview, setPreview] = useState<PlanPreview | null>(null);

  function toggleCourse(course: string) {
    setSelectedCourses((current) => current.includes(course)
      ? current.filter((candidate) => candidate !== course)
      : [...current, course]);
    setPreview(null);
  }

  function showPreview() {
    const submitted = request.trim();
    if (selectedCourses.length === 0 || !submitted) return;
    setPreview({ courses: selectedCourses, request: submitted });
  }

  return <div className="workspace-layout agent-workspace">
    <aside className="workspace-context-panel agent-context" aria-label="AI 작업 설정">
      {railControl}
      <header className="context-panel-header">
        <div className="context-eyebrow-row">
          <p className="eyebrow">AI WORKSPACE</p>
          <ContextHelp id="agent-context-tooltip" label="Serinder AI 안내">
            자료를 찾거나 일정 조율 흐름을 설계해요.
          </ContextHelp>
        </div>
        <h2>Serinder AI</h2>
      </header>
      <nav aria-label="AI 작업 방식">
        <ModeButton label="자료 질문" description="읽기 전용 RAG"
          active={mode === 'rag'} onClick={() => setMode('rag')} />
        <ModeButton label="일정 Agent" description="계획 미리보기"
          active={mode === 'planner'} onClick={() => setMode('planner')} />
      </nav>
      <div className="context-divider" />
      <section className="agent-context-note">
        <strong>{mode === 'rag' ? '현재 가능한 기능' : '설계 중인 기능'}</strong>
        <p>{mode === 'rag'
          ? '동기화한 eCampus 검색 자료만 근거로 답변합니다.'
          : '과목과 요청을 고른 뒤, 실제 반영 전 계획을 검토하는 흐름입니다.'}</p>
      </section>
    </aside>

    <main className="workspace-main agent-main">
      <header className="workspace-page-header agent-page-header">
        <div>
          <p className="eyebrow">{mode === 'rag' ? 'READ-ONLY RAG' : 'PLANNING AGENT'}</p>
          <h1>Serinder AI</h1>
          <p>{mode === 'rag'
            ? '동기화한 공지·과제·퀴즈·온라인 강의에서 근거를 찾아 답해요.'
            : '학생이 선택한 과목과 요청을 바탕으로 실행 전 계획을 구성해요.'}</p>
        </div>
        <span className={mode === 'rag' ? 'status-badge is-live' : 'mock-badge'}>
          {mode === 'rag' ? '읽기 전용' : '화면 구성용 목업'}
        </span>
      </header>
      {mode === 'rag' ? <section className="agent-rag-surface" aria-label="자료 질문">
        <SerinderAiChat />
      </section> : <section className="agent-planner" aria-label="일정 Agent 목업">
        <div className="agent-builder-card">
          <div className="agent-step-heading"><span>1</span><div><strong>대상 과목 선택</strong><p>일정 조율에 참고할 과목을 고르세요.</p></div></div>
          <fieldset className="agent-course-options">
            <legend className="visually-hidden">대상 과목</legend>
            {MOCK_COURSES.map((course) => <label key={course}>
              <input type="checkbox" checked={selectedCourses.includes(course)}
                onChange={() => toggleCourse(course)} />
              <span>{course}</span>
            </label>)}
          </fieldset>
        </div>
        <div className="agent-builder-card">
          <div className="agent-step-heading"><span>2</span><div><strong>원하는 결과 설명</strong><p>어떤 기준으로 계획을 만들지 적어주세요.</p></div></div>
          <label className="agent-request-label" htmlFor="agent-request">Agent에게 요청할 내용</label>
          <textarea id="agent-request" value={request}
            placeholder="예: 다음 주 마감 과제를 먼저 끝낼 수 있게 순서를 정리해줘"
            onChange={(event) => { setRequest(event.target.value); setPreview(null); }} />
          <button className="primary-button" type="button" onClick={showPreview}
            disabled={selectedCourses.length === 0 || !request.trim()}>계획 미리보기</button>
        </div>
        {preview && <section className="agent-plan-preview" role="region" aria-label="Agent 계획 미리보기">
          <header><div><p className="eyebrow">REVIEW BEFORE ACTION</p><h2>실행 전 계획</h2></div>
            <span className="mock-badge">실행하지 않는 미리보기</span></header>
          <dl>
            <div><dt>대상 과목</dt><dd>{preview.courses.join(', ')}</dd></div>
            <div><dt>요청</dt><dd>{preview.request}</dd></div>
          </dl>
          <ol className="agent-preview-steps">
            <li><span>1</span><div><strong>일정과 마감 조회</strong><p>선택한 과목의 구조화된 일정과 Todo를 확인합니다.</p></div></li>
            <li><span>2</span><div><strong>공지 근거 검색</strong><p>RAG에서 준비물과 제출 조건을 찾아 계획에 보충합니다.</p></div></li>
            <li><span>3</span><div><strong>사용자 확인</strong><p>변경 내역을 보여준 뒤 승인된 항목만 반영합니다.</p></div></li>
          </ol>
        </section>}
      </section>}
    </main>
  </div>;
}

function ModeButton({ label, description, active, onClick }: {
  label: string; description: string; active: boolean; onClick(): void;
}) {
  return <button className="context-mode-button" type="button" aria-label={label}
    aria-pressed={active} onClick={onClick}>
    <strong>{label}</strong><span>{description}</span>
  </button>;
}
