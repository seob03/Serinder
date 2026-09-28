interface LearningProgressPanelProps {
  onConnect(): void;
}

const PREVIEW_WIDTHS = ['82%', '64%', '90%', '72%'];

export function LearningProgressPanel({ onConnect }: LearningProgressPanelProps) {
  return <section className="learning-progress-panel" aria-labelledby="learning-progress-title">
    <header className="learning-progress-header">
      <div>
        <span className="learning-progress-source">eCampus</span>
        <h2 id="learning-progress-title">학습 진도</h2>
      </div>
    </header>
    <div className="learning-progress-lock-area">
      <div className="learning-progress-preview" aria-hidden="true">
        {PREVIEW_WIDTHS.map((width, index) => <div className="learning-progress-preview-row" key={width}>
          <span className="learning-progress-preview-label" />
          <span className="learning-progress-preview-track">
            <span style={{ width }} data-tone={index % 2 === 0 ? 'burgundy' : 'rose'} />
          </span>
        </div>)}
        <span className="learning-progress-preview-fade" />
      </div>
      <div className="learning-progress-lock">
        <strong>eCampus 연동 후 확인할 수 있어요</strong>
        <p>과목별 학습 진도를 한눈에 비교해 보세요</p>
        <button type="button" onClick={onConnect}>eCampus 연동하기</button>
      </div>
    </div>
  </section>;
}
