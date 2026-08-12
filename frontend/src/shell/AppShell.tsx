import { useState } from 'react';
import { AgentPage } from '../agent/AgentPage';
import { DashboardPage } from '../dashboard/DashboardPage';
import { IntegrationsPage } from '../integrations/IntegrationsPage';
import { NoticesPage } from '../notices/NoticesPage';
import { SchedulerPage } from '../scheduler/SchedulerPage';
import { type CalendarMode } from '../dashboard/CalendarModeTabs';
import { seoulDateKey, startOfWeekKey } from '../dashboard/CalendarBoard';
import type { CalendarItem } from '../api/calendar';
import { AppRail, type WorkspaceId } from './AppRail';

interface AppShellProps {
  userEmail: string;
  onLogout(): Promise<void> | void;
}

export function AppShell({ userEmail, onLogout }: AppShellProps) {
  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceId>('calendar');
  const [calendarMode, setCalendarMode] = useState<CalendarMode>('month');
  const [weekStart, setWeekStart] = useState(() => startOfWeekKey(seoulDateKey(new Date().toISOString())));
  const [calendarIntent, setCalendarIntent] = useState<
    { type: 'create-library' } | { type: 'select-library'; item: CalendarItem } | null>(null);

  return <div className="serinder-shell">
    <AppRail activeWorkspace={activeWorkspace} onNavigate={setActiveWorkspace}
      userEmail={userEmail} onLogout={onLogout} />
    <div className="serinder-workspace" data-workspace={activeWorkspace}>
      {activeWorkspace === 'calendar' && (calendarMode === 'placement'
        ? <SchedulerPage mode={calendarMode} onModeChange={setCalendarMode}
          weekStart={weekStart} onWeekStartChange={setWeekStart}
          onCreateLibraryTodo={() => { setCalendarIntent({ type: 'create-library' }); setCalendarMode('month'); }}
          onSelectLibraryTodo={(item) => {
            setCalendarIntent({ type: 'select-library', item }); setCalendarMode('month');
          }} />
        : <DashboardPage mode={calendarMode} onModeChange={setCalendarMode}
          weekStart={weekStart} onWeekStartChange={setWeekStart}
          intent={calendarIntent} onIntentConsumed={() => setCalendarIntent(null)} />)}
      {activeWorkspace === 'notices' && <NoticesPage />}
      {activeWorkspace === 'agent' && <AgentPage />}
      {activeWorkspace === 'integrations' && <IntegrationsPage />}
    </div>
  </div>;
}
