import type { Course } from '../api/calendar';

interface SidebarProps {
  courses: Course[];
  visibleCourseIds: Set<string>;
  view: 'all' | 'remaining';
  onView(view: 'all' | 'remaining'): void;
  onToggleCourse(id: string): void;
  onColor(id: string, color: string): void;
}

export function Sidebar(props: SidebarProps) {
  return <aside className="dashboard-sidebar" aria-label="일정 필터 패널">
    <h1>세린더</h1>
    <h2 className="dashboard-title">내 일정</h2>
    <nav aria-label="일정 보기">
      <button className={props.view === 'all' ? 'active' : ''} type="button" onClick={() => props.onView('all')}>모든 일정</button>
      <button className={props.view === 'remaining' ? 'active' : ''} type="button" onClick={() => props.onView('remaining')}>남은 일정</button>
    </nav>
    <section className="course-filters" aria-labelledby="course-filter-title">
      <h2 id="course-filter-title">강좌</h2>
      {props.courses.map((course) => {
        const visible = props.visibleCourseIds.has(course.id);
        return <div className="course-filter" key={course.id}>
          <input type="checkbox" checked={visible} aria-label={`${course.name} 강좌 ${visible ? '숨기기' : '표시하기'}`}
            onChange={() => props.onToggleCourse(course.id)} />
          <span>{course.name}</span>
          <input type="color" value={course.color} aria-label={`${course.name} 강좌 색상`}
            onChange={(event) => props.onColor(course.id, event.target.value)} />
        </div>;
      })}
    </section>
  </aside>;
}
