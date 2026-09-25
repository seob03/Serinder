import type { ReactNode } from 'react';
import { CalendarModeTabs, type CalendarMode } from './CalendarModeTabs';

interface CalendarWorkspaceHeaderProps {
  mode: CalendarMode;
  onModeChange(mode: CalendarMode): void;
  railControl?: ReactNode;
  context?: ReactNode;
  actions?: ReactNode;
}

export function CalendarWorkspaceHeader({ mode, onModeChange, railControl, context, actions }: CalendarWorkspaceHeaderProps) {
  return <header className="calendar-workspace-header">
    <div className="calendar-workspace-primary">
      {railControl}
      <CalendarModeTabs value={mode} onChange={onModeChange} />
    </div>
    {context && <div className="calendar-workspace-context">{context}</div>}
    {actions && <div className="calendar-workspace-actions">{actions}</div>}
  </header>;
}
