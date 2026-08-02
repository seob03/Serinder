import type { CalendarItem, RecurringSchedule, RecurringScheduleInput, TodoColor, TodoFolder } from '../api/calendar';
import { RecurringSchedules } from './RecurringSchedules';
import { TodoLibrary } from './TodoLibrary';
import { LinkIcon } from './Icons';
import { ProfileMenu } from './ProfileMenu';

interface SidebarProps {
  view: 'all' | 'remaining';
  folders?: TodoFolder[];
  todos?: CalendarItem[];
  onView(view: 'all' | 'remaining'): void;
  onCreateTodo?(): void;
  onCreateFolder?(name: string): Promise<void> | void;
  onUpdateFolder?(id: string, patch: { name?: string; collapsed?: boolean }): Promise<void> | void;
  onDeleteFolder?(id: string): Promise<void> | void;
  onSelectTodo?(todo: CalendarItem): void;
  onMoveTodo?(itemKey: string, folderId: string | null, displayOrder: number): Promise<void> | void;
  onReorderFolders?(folderIds: string[]): Promise<void> | void;
  interactionResetKey?: string;
  recurringSchedules?: RecurringSchedule[];
  onCreateRecurring?(input: RecurringScheduleInput): Promise<void> | void;
  onUpdateRecurring?(id: string, input: RecurringScheduleInput): Promise<void> | void;
  onDeleteRecurring?(id: string): Promise<void> | void;
  palette?: TodoColor[];
  onAddColor?(color: string): Promise<void> | void;
  onDeleteColor?(id: string): Promise<void> | void;
  onReorderColors?(ids: string[]): Promise<void> | void;
  onOpenIntegration?(): void;
  onOpenEcampusSchedules?(): void;
  onOpenEcampusDocuments?(): void;
  onOpenAi?(): void;
  userEmail?: string;
  onLogout?(): Promise<void> | void;
  onTodoContextMenu?(item: CalendarItem, x: number, y: number): void;
}

export function Sidebar(props: SidebarProps) {
  const folders = props.folders ?? [];
  const todos = props.todos ?? [];

  return <aside className="dashboard-sidebar" aria-label="일정 필터 패널">
    <div className="sidebar-scroll-content">
    <h1>세린더</h1>
    <nav aria-label="일정 보기">
      <button className={props.view === 'all' ? 'active' : ''} type="button" onClick={() => props.onView('all')}>모든 일정</button>
      <button className={props.view === 'remaining' ? 'active' : ''} type="button" onClick={() => props.onView('remaining')}>남은 일정</button>
    </nav>
    <div className="sidebar-library-divider" />
    <TodoLibrary folders={folders} items={todos}
      onCreateTodo={() => props.onCreateTodo?.()}
      onCreateFolder={(name) => props.onCreateFolder?.(name)}
      onUpdateFolder={(id, patch) => props.onUpdateFolder?.(id, patch)}
      onDeleteFolder={(id) => props.onDeleteFolder?.(id)}
      onSelectItem={(item) => props.onSelectTodo?.(item)}
      onContextMenu={props.onTodoContextMenu}
      onReorderFolders={(folderIds) => props.onReorderFolders?.(folderIds)}
      interactionResetKey={props.interactionResetKey}
      onMove={(itemKey, folderId, displayOrder) => props.onMoveTodo?.(itemKey, folderId, displayOrder)} />
    <RecurringSchedules schedules={props.recurringSchedules ?? []}
      onCreate={(input) => props.onCreateRecurring?.(input)}
      onUpdate={(id, input) => props.onUpdateRecurring?.(id, input)}
      onDelete={(id) => props.onDeleteRecurring?.(id)}
      palette={props.palette} onAddColor={props.onAddColor}
      onDeleteColor={props.onDeleteColor} onReorderColors={props.onReorderColors} />
    </div>
    <footer className="sidebar-footer">
      <button className="integration-launch ai-launch" type="button"
        aria-label="Serinder AI" onClick={props.onOpenAi}>
        <span className="integration-launch-icon" aria-hidden="true">AI</span>
        <span><strong>Serinder AI</strong><small>동기화한 학습 자료에 질문하기</small></span>
      </button>
      <button className="integration-launch ecampus-launch" type="button"
        aria-label="eCampus 일정 연결" onClick={props.onOpenEcampusSchedules}>
        <span className="integration-launch-icon"><LinkIcon /></span>
        <span><strong>eCampus 일정 연결</strong><small>ICS 일정 · 1시간 자동 갱신</small></span>
      </button>
      <button className="integration-launch ecampus-launch" type="button"
        aria-label="검색 자료 가져오기" onClick={props.onOpenEcampusDocuments}>
        <span className="integration-launch-icon"><LinkIcon /></span>
        <span><strong>검색 자료 가져오기</strong><small>공지 · 과제 · 퀴즈 · 온라인 강의</small></span>
      </button>
      <button className="integration-launch" type="button" aria-label="ICS 연동하기" onClick={props.onOpenIntegration}>
        <span className="integration-launch-icon"><LinkIcon /></span>
        <span><strong>ICS 연동하기</strong><small>파일 또는 URL로 일정 가져오기</small></span>
      </button>
      {props.userEmail && props.onLogout && <>
        <div className="sidebar-footer-divider" />
        <ProfileMenu email={props.userEmail} onLogout={props.onLogout} />
      </>}
    </footer>
  </aside>;
}
