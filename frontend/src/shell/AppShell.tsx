import { useState } from 'react';
import { AgentPage } from '../agent/AgentPage';
import { DashboardPage } from '../dashboard/DashboardPage';
import { IntegrationsPage } from '../integrations/IntegrationsPage';
import { NoticesPage } from '../notices/NoticesPage';
import { SchedulerPage } from '../scheduler/SchedulerPage';
import { type CalendarMode } from '../dashboard/CalendarModeTabs';
import { seoulDateKey, startOfWeekKey } from '../dashboard/calendarDates';
import { AppRail, type WorkspaceId } from './AppRail';

interface AppShellProps {
  userEmail: string;
  onLogout(): Promise<void> | void;
}

export function AppShell({ userEmail, onLogout }: AppShellProps) {
  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceId>('calendar');
  const [calendarMode, setCalendarMode] = useState<CalendarMode>('calendar');
  const [weekStart, setWeekStart] = useState(() => startOfWeekKey(seoulDateKey(new Date().toISOString())));
  function navigate(workspace: WorkspaceId) {
    setActiveWorkspace(workspace);
  }

  return <div className="serinder-shell">
    <AppRail activeWorkspace={activeWorkspace} onNavigate={navigate}
      userEmail={userEmail} onLogout={onLogout} />
    <div className="serinder-workspace" data-workspace={activeWorkspace}>
      {activeWorkspace === 'calendar' && (calendarMode === 'placement'
        ? <SchedulerPage mode={calendarMode} onModeChange={setCalendarMode}
          weekStart={weekStart} onWeekStartChange={setWeekStart} />
        : <DashboardPage onModeChange={setCalendarMode}
          weekStart={weekStart} onWeekStartChange={setWeekStart}
          onOpenIntegrations={() => navigate('integrations')} />)}
      {activeWorkspace === 'notices' && <NoticesPage />}
      {activeWorkspace === 'agent' && <AgentPage />}
      {activeWorkspace === 'integrations' && <IntegrationsPage />}
    </div>
  </div>;
}
