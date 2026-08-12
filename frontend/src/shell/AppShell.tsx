import { useEffect, useState } from 'react';
import { AgentPage } from '../agent/AgentPage';
import { DashboardPage } from '../dashboard/DashboardPage';
import { IntegrationsPage } from '../integrations/IntegrationsPage';
import { NoticesPage } from '../notices/NoticesPage';
import { SchedulerPage } from '../scheduler/SchedulerPage';
import { type CalendarMode } from '../dashboard/CalendarModeTabs';
import { seoulDateKey, startOfWeekKey } from '../dashboard/CalendarBoard';
import { AppRail, type WorkspaceId } from './AppRail';

interface AppShellProps {
  userEmail: string;
  onLogout(): Promise<void> | void;
}

export function AppShell({ userEmail, onLogout }: AppShellProps) {
  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceId>('calendar');
  const [calendarMode, setCalendarMode] = useState<CalendarMode>('month');
  const [weekStart, setWeekStart] = useState(() => startOfWeekKey(seoulDateKey(new Date().toISOString())));
  const [railPinned, setRailPinned] = useState(() => localStorage.getItem('serinder.app-rail-pinned') === 'true');
  const [railRevealed, setRailRevealed] = useState(false);
  const [mobileNavigation, setMobileNavigation] = useState(() => mobileNavigationMatches());
  const railVisible = railPinned || railRevealed || mobileNavigation;

  useEffect(() => {
    localStorage.setItem('serinder.app-rail-pinned', String(railPinned));
  }, [railPinned]);

  useEffect(() => {
    if (!window.matchMedia) return undefined;
    const query = window.matchMedia('(max-width: 720px)');
    const update = () => setMobileNavigation(query.matches);
    query.addEventListener('change', update);
    return () => query.removeEventListener('change', update);
  }, []);

  function navigate(workspace: WorkspaceId) {
    setActiveWorkspace(workspace);
    if (!railPinned) setRailRevealed(false);
  }

  const railControl = <button className="rail-visibility-toggle" type="button"
    aria-label={railPinned ? '공통 메뉴바 자동 숨김' : '공통 메뉴바 고정'}
    aria-pressed={railPinned} title={railPinned ? '공통 메뉴바 자동 숨김 사용' : '공통 메뉴바 항상 열기'}
    onClick={() => { setRailPinned((pinned) => !pinned); setRailRevealed(false); }}>
    <svg aria-hidden="true" viewBox="0 0 24 24">
      <rect x="3.5" y="4" width="17" height="16" rx="2.5" />
      <path d="M8.5 4v16" />
    </svg>
  </button>;

  return <div className="serinder-shell" data-rail-pinned={railPinned} data-rail-visible={railVisible}>
    <div className="app-rail-layer" onPointerLeave={() => { if (!railPinned) setRailRevealed(false); }}>
      <button className="app-rail-reveal-zone" type="button" aria-label="공통 메뉴바 열기"
        onPointerEnter={() => setRailRevealed(true)} onFocus={() => setRailRevealed(true)} />
      <AppRail activeWorkspace={activeWorkspace} onNavigate={navigate}
        userEmail={userEmail} onLogout={onLogout} hidden={!railVisible} />
    </div>
    <div className="serinder-workspace" data-workspace={activeWorkspace}>
      {activeWorkspace === 'calendar' && (calendarMode === 'placement'
        ? <SchedulerPage mode={calendarMode} onModeChange={setCalendarMode}
          weekStart={weekStart} onWeekStartChange={setWeekStart} railControl={railControl} />
        : <DashboardPage mode={calendarMode} onModeChange={setCalendarMode}
          weekStart={weekStart} onWeekStartChange={setWeekStart} railControl={railControl} />)}
      {activeWorkspace === 'notices' && <NoticesPage railControl={railControl} />}
      {activeWorkspace === 'agent' && <AgentPage railControl={railControl} />}
      {activeWorkspace === 'integrations' && <IntegrationsPage railControl={railControl} />}
    </div>
  </div>;
}

function mobileNavigationMatches() {
  return typeof window !== 'undefined' && Boolean(window.matchMedia?.('(max-width: 720px)').matches);
}
