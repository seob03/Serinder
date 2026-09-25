import { useEffect, useState, type ReactNode } from 'react';
import {
  getCalendarSubscription,
  type CalendarSubscription,
} from '../api/calendar';
import { CalendarIcon, NoticeIcon } from '../dashboard/Icons';
import { EcampusSyncDialog, type EcampusSyncMode } from '../import/EcampusSyncDialog';

export function IntegrationsPage({ railControl }: { railControl?: ReactNode } = {}) {
  const [subscription, setSubscription] = useState<CalendarSubscription>({ configured: false });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [ecampusMode, setEcampusMode] = useState<EcampusSyncMode | null>(null);

  useEffect(() => {
    let active = true;
    getCalendarSubscription().then((loaded) => {
      if (active) setSubscription(loaded);
    }).catch(() => {
      if (active) setError('eCampus 일정 연결 정보를 불러오지 못했습니다.');
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, []);

  async function refreshConnectionState() {
    try {
      setSubscription(await getCalendarSubscription());
      setError('');
    } catch {
      setError('연결 상태를 새로 확인하지 못했습니다.');
    }
  }

  return <div className="workspace-layout integrations-workspace">
    <main className="workspace-main integrations-main">
      <header className="workspace-page-header">
        {railControl}
        <div>
          <h1>연동 관리</h1>
          <p>일정은 자동으로, AI가 참고할 학습 자료는 필요할 때 가져오세요.</p>
        </div>
      </header>
      {loading && <p role="status">연동 상태 확인 중…</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      {subscription.configured && <section className="connection-summary" aria-label="현재 eCampus 일정 연결">
        <div className="connection-summary-heading">
          <span className={`subscription-status-dot ${subscription.active === false ? 'is-error' : ''}`} />
          <div><strong>{subscription.active === false ? '갱신 확인 필요' : '자동 갱신 중'}</strong>
            <span>{subscription.active === false ? '일정 연결을 다시 확인해 주세요.' : 'eCampus 자동 갱신 · 1시간마다 확인'}</span></div>
        </div>
        {subscription.maskedUrl && <code>{subscription.maskedUrl}</code>}
      </section>}
      <section className="integration-card-grid" aria-label="연동 기능">
        <IntegrationCard icon={<CalendarIcon />} eyebrow="자동 갱신"
          title="eCampus 일정 연결" description="포털에 한 번 로그인해 개인 ICS URL을 찾고, 일정을 자동 갱신합니다."
          meta="일정 · 1시간 자동 갱신" actionLabel="eCampus 일정 연결 열기"
          actionText={subscription.configured ? '연결 다시 설정' : '일정 연결'} onClick={() => setEcampusMode('schedules')} />
        <IntegrationCard icon={<NoticeIcon />} eyebrow="필요할 때 가져오기"
          title="검색 자료 가져오기" description="AI가 공지·과제·퀴즈·온라인 강의 내용을 찾아 답할 수 있도록 학습 자료를 가져옵니다."
          meta="공지 · 과제 · 퀴즈 · 온라인 강의" actionLabel="검색 자료 가져오기 열기"
          actionText="자료 가져오기" onClick={() => setEcampusMode('documents')} />
      </section>
      <p className="integration-security-note"><strong>계정 보안</strong>
        세종대 학번과 비밀번호는 동기화 요청에만 사용하며 저장하지 않습니다.</p>
    </main>
    <EcampusSyncDialog open={ecampusMode !== null} mode={ecampusMode ?? 'schedules'}
      onClose={() => setEcampusMode(null)}
      onSynced={(mode) => { if (mode === 'schedules') void refreshConnectionState(); }} />
  </div>;
}

function IntegrationCard({ icon, eyebrow, title, description, meta, actionLabel, actionText, onClick }: {
  icon: ReactNode; eyebrow: string; title: string; description: string; meta: string;
  actionLabel: string; actionText: string; onClick(): void;
}) {
  return <article className="integration-card">
    <div className="integration-card-icon" aria-hidden="true">{icon}</div>
    <div className="integration-card-copy">
      <p className="eyebrow">{eyebrow}</p>
      <h2>{title}</h2>
      <p>{description}</p>
      <span className="integration-card-meta">{meta}</span>
    </div>
    <button className="secondary-button" type="button" aria-label={actionLabel} onClick={onClick}>{actionText}</button>
  </article>;
}
