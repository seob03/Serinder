import { SerinderAiChat } from './SerinderAiChat';

interface SerinderAiPanelProps {
  onClose(): void;
}

export function SerinderAiPanel({ onClose }: SerinderAiPanelProps) {
  return <aside className="serinder-ai-panel" role="dialog"
    aria-labelledby="serinder-ai-title" aria-modal="false">
    <header className="serinder-ai-header">
      <div>
        <p className="eyebrow">READ-ONLY RAG</p>
        <h2 id="serinder-ai-title">Serinder AI</h2>
      </div>
      <button className="icon-button" type="button" aria-label="Serinder AI 닫기"
        onClick={onClose}>×</button>
    </header>
    <p className="serinder-ai-description">
      동기화한 eCampus 공지, 과제, 퀴즈, 온라인 강의 자료에서만 답을 찾아요.
      일정이나 Todo는 변경하지 않습니다.
    </p>

    <SerinderAiChat />
  </aside>;
}
