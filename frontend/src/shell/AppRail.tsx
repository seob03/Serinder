import type { ReactNode } from 'react';
import {
  AiIcon,
  CalendarIcon,
  ConnectionsIcon,
  NoticeIcon,
  SchedulerIcon,
} from '../dashboard/Icons';
import { ProfileMenu } from '../dashboard/ProfileMenu';

export type WorkspaceId = 'calendar' | 'scheduler' | 'notices' | 'agent' | 'integrations';

interface AppRailProps {
  activeWorkspace: WorkspaceId;
  onNavigate(workspace: WorkspaceId): void;
  userEmail: string;
  onLogout(): Promise<void> | void;
}

const PRIMARY_ITEMS: { id: WorkspaceId; label: string; icon: ReactNode }[] = [
  { id: 'calendar', label: '캘린더', icon: <CalendarIcon /> },
  { id: 'scheduler', label: '시간표', icon: <SchedulerIcon /> },
  { id: 'notices', label: '공지', icon: <NoticeIcon /> },
  { id: 'agent', label: 'Serinder AI', icon: <AiIcon /> },
];

export function AppRail({ activeWorkspace, onNavigate, userEmail, onLogout }: AppRailProps) {
  return <aside className="app-rail">
    <div className="app-rail-brand" aria-label="Serinder">
      <span aria-hidden="true">
        <img src="/serinder-logo.svg" alt="" />
      </span>
      <strong>Serinder</strong>
    </div>
    <nav className="app-rail-navigation" aria-label="주 작업공간">
      {PRIMARY_ITEMS.map((item) => <RailButton key={item.id} {...item}
        active={activeWorkspace === item.id} onClick={() => onNavigate(item.id)} />)}
    </nav>
    <div className="app-rail-footer">
      <RailButton id="integrations" label="연동 관리" icon={<ConnectionsIcon />}
        active={activeWorkspace === 'integrations'} onClick={() => onNavigate('integrations')} />
      <ProfileMenu email={userEmail} onLogout={onLogout} />
    </div>
  </aside>;
}

interface RailButtonProps {
  id: WorkspaceId;
  label: string;
  icon: ReactNode;
  active: boolean;
  onClick(): void;
}

function RailButton({ label, icon, active, onClick }: RailButtonProps) {
  return <button className="app-rail-button" type="button" title={label}
    aria-label={label} aria-current={active ? 'page' : undefined} onClick={onClick}>
    <span className="app-rail-icon" aria-hidden="true">{icon}</span>
    <span className="app-rail-label">{label}</span>
  </button>;
}
