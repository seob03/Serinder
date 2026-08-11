import type { CalendarItem, RecurringSchedule, RecurringScheduleInput, TodoColor, TodoFolder } from '../api/calendar';
import { RecurringSchedules } from './RecurringSchedules';
import { TodoLibrary } from './TodoLibrary';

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
  onReorderTodoItems?(folderId: string | null, itemKeys: string[]): Promise<void> | void;
  onReorderFolders?(folderIds: string[]): Promise<void> | void;
  interactionResetKey?: string;
  recurringSchedules?: RecurringSchedule[];
  onCreateRecurring?(input: RecurringScheduleInput): Promise<void> | void;
  onUpdateRecurring?(id: string, input: RecurringScheduleInput): Promise<void> | void;
  onDeleteRecurring?(id: string): Promise<void> | void;
  palette?: TodoColor[];
  onAddColor?(label: string, color: string): Promise<void> | void;
  onUpdateColor?(id: string, label: string, color: string): Promise<void> | void;
  onDeleteColor?(id: string): Promise<void> | void;
  onTodoContextMenu?(item: CalendarItem, x: number, y: number): void;
}

export function Sidebar(props: SidebarProps) {
  const folders = props.folders ?? [];
  const todos = props.todos ?? [];

  return <aside className="dashboard-sidebar" aria-label="캘린더 보조 패널">
    <div className="sidebar-scroll-content">
      <header className="context-panel-header calendar-context-header">
        <p className="eyebrow">CALENDAR</p>
        <h2>내 캘린더</h2>
        <span className="context-description">Todo로 해야할 일을 관리해 보세요.</span>
      </header>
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
        onReorderItems={(folderId, itemKeys) => props.onReorderTodoItems?.(folderId, itemKeys)}
        interactionResetKey={props.interactionResetKey}
        onMove={(itemKey, folderId, displayOrder) => props.onMoveTodo?.(itemKey, folderId, displayOrder)} />
      <RecurringSchedules schedules={props.recurringSchedules ?? []}
        onCreate={(input) => props.onCreateRecurring?.(input)}
        onUpdate={(id, input) => props.onUpdateRecurring?.(id, input)}
        onDelete={(id) => props.onDeleteRecurring?.(id)}
        palette={props.palette} onAddColor={props.onAddColor} onUpdateColor={props.onUpdateColor}
        onDeleteColor={props.onDeleteColor} />
    </div>
  </aside>;
}
