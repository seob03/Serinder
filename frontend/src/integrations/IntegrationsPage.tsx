import { useEffect, useState, type ReactNode } from 'react';
import {
  getCalendarSubscription,
  type CalendarSubscription,
} from '../api/calendar';
import { CalendarIcon, NoticeIcon } from '../dashboard/Icons';
import { EcampusSyncDialog, type EcampusSyncMode } from '../import/EcampusSyncDialog';
import { ContextHelp } from '../shell/ContextHelp';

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
    <aside className="workspace-context-panel integrations-context" aria-label="연동 상태">
      {railControl}
      <header className="context-panel-header">
        <div className="context-eyebrow-row">
          <p className="eyebrow">CONNECTIONS</p>
          <ContextHelp id="integrations-context-tooltip" label="연동 관리 안내">
            외부 일정과 검색 자료를 한곳에서 관리해요.
          </ContextHelp>
        </div>
        <h2>연동 관리</h2>
      </header>
      <section className="connection-health" aria-labelledby="connection-health-title">
        <h3 id="connection-health-title">현재 상태</h3>
        {loading ? <p>연동 상태 확인 중…</p> : <>
          <StatusRow label="eCampus 자동 갱신" active={subscription.configured && subscription.active !== false} />
          <StatusRow label="eCampus 일정" active={subscription.configured} />
          <StatusRow label="검색 자료" active={false} labelWhenInactive="필요할 때 가져오기" />
        </>}
      </section>
      <div className="context-divider" />
      <p className="integration-security-note">
        <strong>계정 보안</strong>
        세종대 학번과 비밀번호는 동기화 요청에만 사용하며 저장하지 않습니다.
      </p>
    </aside>

    <main className="workspace-main integrations-main">
      <header className="workspace-page-header">
        <div>
          <p className="eyebrow">DATA CONNECTIONS</p>
          <h1>연동 관리</h1>
          <p>일정과 검색 자료의 연결 방식이 서로 섞이지 않도록 목적별로 나눴어요.</p>
        </div>
      </header>
      {error && <p className="form-error" role="alert">{error}</p>}
      {subscription.configured && <section className="connection-summary" aria-label="현재 eCampus 일정 연결">
        <div className="connection-summary-heading">
          <span className={`subscription-status-dot ${subscription.active === false ? 'is-error' : ''}`} />
          <div><strong>{subscription.active === false ? '갱신 확인 필요' : '자동 갱신 중'}</strong>
            <span>eCampus 일정 URL을 1시간마다 확인합니다.</span></div>
        </div>
        {subscription.maskedUrl && <code>{subscription.maskedUrl}</code>}
      </section>}
      <section className="integration-card-grid" aria-label="연동 기능">
        <IntegrationCard icon={<CalendarIcon />} eyebrow="SEJONG ECAMPUS"
          title="eCampus 일정 연결" description="포털에 한 번 로그인해 개인 ICS URL을 찾고, 일정을 자동 갱신합니다."
          meta="일정 · 1시간 자동 갱신" actionLabel="eCampus 일정 연결 열기"
          actionText={subscription.configured ? '연결 다시 설정' : '일정 연결'} onClick={() => setEcampusMode('schedules')} />
        <IntegrationCard icon={<NoticeIcon />} eyebrow="RAG SOURCES"
          title="검색 자료 가져오기" description="수강 중인 강좌의 공지·과제·퀴즈·온라인 강의를 RAG 검색 자료로 저장합니다."
          meta="공지 · 과제 · 퀴즈 · 온라인 강의" actionLabel="검색 자료 가져오기 열기"
          actionText="자료 가져오기" onClick={() => setEcampusMode('documents')} />
      </section>
    </main>
    <EcampusSyncDialog open={ecampusMode !== null} mode={ecampusMode ?? 'schedules'}
      onClose={() => setEcampusMode(null)}
      onSynced={(mode) => { if (mode === 'schedules') void refreshConnectionState(); }} />
  </div>;
}

function StatusRow({ label, active, labelWhenInactive = '연결 필요' }: {
  label: string; active: boolean; labelWhenInactive?: string;
}) {
  return <div className="connection-status-row">
    <span className={`connection-status-indicator ${active ? 'is-active' : ''}`} aria-hidden="true" />
    <span>{label}</span><small>{active ? '연결됨' : labelWhenInactive}</small>
  </div>;
}

function IntegrationCard({ icon, eyebrow, title, description, meta, actionLabel, actionText, onClick }: {
  icon: ReactNode; eyebrow: string; title: string; description: string; meta: string;
  actionLabel: string; actionText: string; onClick(): void;
}) {
  return <article className="integration-card">
    <div className="integration-card-icon" aria-hidden="true">{icon}</div>
    <p className="eyebrow">{eyebrow}</p>
    <h2>{title}</h2>
    <p>{description}</p>
    <span className="integration-card-meta">{meta}</span>
    <button className="secondary-button" type="button" aria-label={actionLabel} onClick={onClick}>{actionText}</button>
  </article>;
}
