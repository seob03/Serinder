import { useState } from 'react';
import { AgentPage } from '../agent/AgentPage';
import { DashboardPage } from '../dashboard/DashboardPage';
import { IntegrationsPage } from '../integrations/IntegrationsPage';
import { NoticesPage } from '../notices/NoticesPage';
import { SchedulerPage } from '../scheduler/SchedulerPage';
import { AppRail, type WorkspaceId } from './AppRail';

interface AppShellProps {
  userEmail: string;
  onLogout(): Promise<void> | void;
}

export function AppShell({ userEmail, onLogout }: AppShellProps) {
  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceId>('calendar');

  return <div className="serinder-shell">
    <AppRail activeWorkspace={activeWorkspace} onNavigate={setActiveWorkspace}
      userEmail={userEmail} onLogout={onLogout} />
    <div className="serinder-workspace" data-workspace={activeWorkspace}>
      {activeWorkspace === 'calendar' && <DashboardPage />}
      {activeWorkspace === 'scheduler' && <SchedulerPage />}
      {activeWorkspace === 'notices' && <NoticesPage />}
      {activeWorkspace === 'agent' && <AgentPage />}
      {activeWorkspace === 'integrations' && <IntegrationsPage />}
    </div>
  </div>;
}
