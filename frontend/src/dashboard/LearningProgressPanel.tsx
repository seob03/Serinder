import { useCallback, useEffect, useState } from 'react';
import {
  getEcampusLearningProgress,
  type EcampusLearningProgressResult,
} from '../api/ecampus';

interface LearningProgressPanelProps {
  onConnect(): void;
}

const PREVIEW_WIDTHS = ['82%', '64%', '90%', '72%'];

export function LearningProgressPanel({ onConnect }: LearningProgressPanelProps) {
  const [result, setResult] = useState<EcampusLearningProgressResult | null>(null);
  const [failed, setFailed] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    setFailed(false);
    getEcampusLearningProgress()
      .then((loaded) => { if (active) setResult(loaded); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [revision]);

  const retry = useCallback(() => {
    setResult(null);
    setRevision((current) => current + 1);
  }, []);

  return <section className="learning-progress-panel" aria-labelledby="learning-progress-title">
    <header className="learning-progress-header">
      <div>
        <span className="learning-progress-source">eCampus</span>
        <h2 id="learning-progress-title">학습 진도</h2>
      </div>
      {result?.available && result.courses.length > 0
        && <span className="learning-progress-course-count">{result.courses.length}과목</span>}
    </header>
    {failed
      ? <div className="learning-progress-message" role="alert">
        <strong>학습 진도를 불러오지 못했어요</strong>
        <button type="button" onClick={retry}>다시 불러오기</button>
      </div>
      : result === null
        ? <div className="learning-progress-loading" role="status">학습 진도 불러오는 중</div>
        : result.available
          ? <ConnectedProgress result={result} />
          : <LockedProgress onConnect={onConnect} />}
  </section>;
}

function ConnectedProgress({ result }: { result: EcampusLearningProgressResult }) {
  if (result.courses.length === 0) {
    return <div className="learning-progress-message">
      <strong>표시할 동영상 강좌가 없어요</strong>
      <p>eCampus에 학습률이 생기면 다음 연동 때 표시됩니다.</p>
    </div>;
  }

  return <div className="learning-progress-list">
    {result.courses.map((course) => {
      const achievement = clamp(course.achievementRate);
      return <article className="learning-progress-course" key={course.courseId}>
        <div className="learning-progress-course-heading">
          <strong title={course.courseName}>{course.courseName}</strong>
          <span>{formatRate(achievement)}%</span>
        </div>
        <div className="learning-progress-bar" role="progressbar"
          aria-label={`${course.courseName} 학습 진도`}
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={achievement}>
          <span style={{ width: `${achievement}%` }} />
        </div>
        <div className="learning-progress-comparison">
          <span>나 {formatRate(course.myRate)}%</span>
          <span>고학습 {formatRate(course.highRate)}%</span>
        </div>
      </article>;
    })}
  </div>;
}

function LockedProgress({ onConnect }: { onConnect(): void }) {
  return <div className="learning-progress-lock-area">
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
  </div>;
}

function clamp(value: number) {
  return Math.max(0, Math.min(100, value));
}

function formatRate(value: number) {
  return new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 1 }).format(value);
}
