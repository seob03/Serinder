import { useState, type DragEvent, type FormEvent } from 'react';
import type { CalendarItem, Course, TodoFolder } from '../api/calendar';
import { CALENDAR_DRAG_TYPE, calendarItemKey } from '../todos/todoScheduling';
import { TODO_COLORS } from '../todos/TodoEditor';

interface SidebarProps {
  courses: Course[];
  visibleCourseIds: Set<string>;
  view: 'all' | 'remaining';
  folders?: TodoFolder[];
  todos?: CalendarItem[];
  onView(view: 'all' | 'remaining'): void;
  onToggleCourse(id: string): void;
  onColor(id: string, color: string): void;
  onCreateFolder?(name: string): Promise<void> | void;
  onUpdateFolder?(id: string, patch: { name?: string; collapsed?: boolean }): Promise<void> | void;
  onDeleteFolder?(id: string): Promise<void> | void;
  onSelectTodo?(todo: CalendarItem): void;
  onOpenIntegration?(): void;
}

export function Sidebar(props: SidebarProps) {
  const folders = props.folders ?? [];
  const todos = uniqueTodos(props.todos ?? []);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState('');
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [rename, setRename] = useState('');

  function submitNew(event: FormEvent) {
    event.preventDefault();
    const value = newName.trim();
    if (!value) return;
    void props.onCreateFolder?.(value);
    setNewName('');
    setCreating(false);
  }

  function submitRename(event: FormEvent, folder: TodoFolder) {
    event.preventDefault();
    const value = rename.trim();
    if (value && value !== folder.name) void props.onUpdateFolder?.(folder.id, { name: value });
    setRenamingId(null);
  }

  return <aside className="dashboard-sidebar" aria-label="일정 필터 패널">
    <div className="sidebar-scroll-content">
    <h1>세린더</h1>
    <h2 className="dashboard-title">내 일정</h2>
    <nav aria-label="일정 보기">
      <button className={props.view === 'all' ? 'active' : ''} type="button" onClick={() => props.onView('all')}>모든 일정</button>
      <button className={props.view === 'remaining' ? 'active' : ''} type="button" onClick={() => props.onView('remaining')}>남은 일정</button>
    </nav>
    <section className="todo-folders" aria-labelledby="todo-folder-title">
      <div className="sidebar-section-title"><h2 id="todo-folder-title">Todo</h2>
        <button type="button" aria-label="새 Todo 폴더" onClick={() => setCreating((value) => !value)}>＋</button></div>
      {creating && <form className="folder-name-form" onSubmit={submitNew}>
        <input autoFocus aria-label="새 폴더 이름" maxLength={200} value={newName} onChange={(event) => setNewName(event.target.value)} />
        <button type="submit">추가</button>
      </form>}
      {folders.map((folder) => {
        const folderTodos = sortTodos(todos.filter((todo) => todo.folderId === folder.id));
        const remaining = folderTodos.filter((todo) => !todo.completed).length;
        return <div className="todo-folder" key={folder.id}>
          <div className="todo-folder-header">
            <button type="button" aria-label={`${folder.name} 폴더 ${folder.collapsed ? '펼치기' : '접기'}`}
              aria-expanded={!folder.collapsed}
              onClick={() => void props.onUpdateFolder?.(folder.id, { collapsed: !folder.collapsed })}>
              <span aria-hidden="true">{folder.collapsed ? '›' : '⌄'}</span> {folder.name}
            </button>
            {folder.collapsed && <span className="folder-count" aria-label={`${folder.name} 미완료 ${remaining}개`}>{remaining}</span>}
            <button type="button" aria-label={`${folder.name} 폴더 이름 변경`}
              onClick={() => { setRenamingId(folder.id); setRename(folder.name); }}>✎</button>
            <button type="button" aria-label={`${folder.name} 폴더 삭제`} onClick={() => void props.onDeleteFolder?.(folder.id)}>×</button>
          </div>
          {renamingId === folder.id && <form className="folder-name-form" onSubmit={(event) => submitRename(event, folder)}>
            <input autoFocus aria-label={`${folder.name} 폴더 이름`} maxLength={200} value={rename}
              onChange={(event) => setRename(event.target.value)} />
            <button type="submit">저장</button>
          </form>}
          {!folder.collapsed && <TodoRows todos={folderTodos} onSelect={props.onSelectTodo} />}
        </div>;
      })}
      <div className="todo-folder unfiled-todos">
        <div className="todo-folder-header"><span>미분류</span></div>
        <TodoRows todos={sortTodos(todos.filter((todo) => !todo.folderId))} onSelect={props.onSelectTodo} />
      </div>
    </section>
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

function TodoRows({ todos, onSelect }: { todos: CalendarItem[]; onSelect?(todo: CalendarItem): void }) {
  if (todos.length === 0) return <p className="empty-folder">할 일이 없습니다.</p>;
  return <ul className="sidebar-todo-list">
    {todos.map((todo) => <li key={todo.id} style={{ '--item-color': todo.color } as React.CSSProperties}>
      <button type="button" draggable aria-label={`${todo.title} 할 일 열기`}
        onDragStart={(event) => beginDrag(event, todo)} onClick={() => onSelect?.(todo)}>
        {todo.important && <span aria-label="중요">★</span>} {todo.title}
      </button>
    </li>)}
  </ul>;
}

function beginDrag(event: DragEvent, item: CalendarItem) {
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData(CALENDAR_DRAG_TYPE, calendarItemKey(item));
}

function uniqueTodos(items: CalendarItem[]) {
  return [...new Map(items.filter((item) => item.type === 'PERSONAL_TODO').map((item) => [item.id, item])).values()];
}

function sortTodos(items: CalendarItem[]) {
  return [...items].sort((left, right) => Number(right.important) - Number(left.important)
    || left.displayOrder - right.displayOrder || left.title.localeCompare(right.title, 'ko'));
}
