import type { CalendarItem, Course, TodoFolder } from '../api/calendar';
import { TODO_COLORS } from '../todos/TodoEditor';
import { TodoLibrary } from './TodoLibrary';

interface SidebarProps {
  courses: Course[];
  visibleCourseIds: Set<string>;
  view: 'all' | 'remaining';
  folders?: TodoFolder[];
  todos?: CalendarItem[];
  onView(view: 'all' | 'remaining'): void;
  onToggleCourse(id: string): void;
  onColor(id: string, color: string): void;
  onCreateTodo?(title: string): Promise<void> | void;
  onCreateFolder?(name: string): Promise<void> | void;
  onUpdateFolder?(id: string, patch: { name?: string; collapsed?: boolean }): Promise<void> | void;
  onDeleteFolder?(id: string): Promise<void> | void;
  onSelectTodo?(todo: CalendarItem): void;
  onMoveTodo?(itemKey: string, folderId: string | null, displayOrder: number): Promise<void> | void;
  onOpenIntegration?(): void;
}

export function Sidebar(props: SidebarProps) {
  const folders = props.folders ?? [];
  const todos = props.todos ?? [];

  return <aside className="dashboard-sidebar" aria-label="일정 필터 패널">
    <div className="sidebar-scroll-content">
    <h1>세린더</h1>
    <h2 className="dashboard-title">내 일정</h2>
    <nav aria-label="일정 보기">
      <button className={props.view === 'all' ? 'active' : ''} type="button" onClick={() => props.onView('all')}>모든 일정</button>
      <button className={props.view === 'remaining' ? 'active' : ''} type="button" onClick={() => props.onView('remaining')}>남은 일정</button>
    </nav>
    <TodoLibrary folders={folders} items={todos}
      onCreateTodo={(title) => props.onCreateTodo?.(title)}
      onCreateFolder={(name) => props.onCreateFolder?.(name)}
      onUpdateFolder={(id, patch) => props.onUpdateFolder?.(id, patch)}
      onDeleteFolder={(id) => props.onDeleteFolder?.(id)}
      onSelectItem={(item) => props.onSelectTodo?.(item)}
      onMove={(itemKey, folderId, displayOrder) => props.onMoveTodo?.(itemKey, folderId, displayOrder)} />
    <section className="course-filters" aria-labelledby="course-filter-title">
      <h2 id="course-filter-title">강좌</h2>
      {props.courses.map((course) => {
        const visible = props.visibleCourseIds.has(course.id);
        return <div className="course-filter" key={course.id}>
          <input type="checkbox" checked={visible} aria-label={`${course.name} 강좌 ${visible ? '숨기기' : '표시하기'}`}
            onChange={() => props.onToggleCourse(course.id)} />
          <span>{course.name}</span>
          <fieldset className="course-palette"><legend>{course.name} 강좌 색상</legend>
            {TODO_COLORS.map((option) => <label key={option.value} title={option.label}>
              <input type="radio" name={`course-color-${course.id}`} aria-label={`${course.name} ${option.label}`}
                value={option.value} checked={course.color.toUpperCase() === option.value}
                onChange={() => props.onColor(course.id, option.value)} />
              <span style={{ '--todo-color': option.value } as React.CSSProperties} />
            </label>)}
          </fieldset>
        </div>;
      })}
    </section>
    </div>
    <footer className="sidebar-footer">
      <button className="integration-launch" type="button" aria-label="ICS 연동하기" onClick={props.onOpenIntegration}>
        <span className="integration-launch-icon" aria-hidden="true">↗</span>
        <span><strong>ICS 연동하기</strong><small>파일 또는 URL로 일정 가져오기</small></span>
      </button>
    </footer>
  </aside>;
}
