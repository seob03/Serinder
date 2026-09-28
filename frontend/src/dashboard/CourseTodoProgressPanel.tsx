import { useCallback, useEffect, useState } from 'react';
import {
  getCourseTodoProgress,
  type CourseTodoProgress,
} from '../api/calendar';

interface CourseTodoProgressPanelProps {
  onConnect(): void;
  refreshKey: number;
}

export function CourseTodoProgressPanel({
  onConnect,
  refreshKey,
}: CourseTodoProgressPanelProps) {
  const [courses, setCourses] = useState<CourseTodoProgress[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [retryRevision, setRetryRevision] = useState(0);

  useEffect(() => {
    let active = true;
    setFailed(false);
    getCourseTodoProgress()
      .then((loaded) => { if (active) setCourses(loaded); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [refreshKey, retryRevision]);

  const retry = useCallback(() => {
    setCourses(null);
    setRetryRevision((current) => current + 1);
  }, []);

  const totalCount = courses?.reduce((sum, course) => sum + course.totalCount, 0) ?? 0;
  const completedCount = courses?.reduce((sum, course) => sum + course.completedCount, 0) ?? 0;

  return <section className="course-progress-panel" aria-labelledby="course-progress-title">
    <header className="course-progress-header">
      <div>
        <span className="course-progress-source">NOW</span>
        <h2 id="course-progress-title">지금 할 일</h2>
        <p className="course-progress-description">현재 수강 가능하거나 이번 주에 마감되는 Todo</p>
      </div>
      {courses && courses.length > 0
        && <span className="course-progress-course-count">
          {totalCount}개 중 {completedCount}개 완료
        </span>}
    </header>
    {failed
      ? <div className="course-progress-message" role="alert">
        <strong>진행도를 불러오지 못했어요</strong>
        <button type="button" onClick={retry}>다시 불러오기</button>
      </div>
      : courses === null
        ? <div className="course-progress-loading" role="status">지금 할 일 불러오는 중</div>
        : courses.length === 0
          ? <EmptyProgress onConnect={onConnect} />
          : <ProgressList courses={courses} />}
  </section>;
}

function ProgressList({ courses }: { courses: CourseTodoProgress[] }) {
  return <div className="course-progress-list">
    {courses.map((course) => {
      const completionRate = clamp(course.completionRate);
      return <article className="course-progress-course"
        key={course.courseId ?? course.courseName}>
        <div className="course-progress-course-heading">
          <strong title={course.courseName}>{course.courseName}</strong>
          <span>{formatRate(completionRate)}%</span>
        </div>
        <div className="course-progress-bar" role="progressbar"
          aria-label={`${course.courseName} Todo 진행도`}
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={completionRate}>
          <span style={{ width: `${completionRate}%` }} />
        </div>
        <p className="course-progress-count">
          {course.completedCount} / {course.totalCount} 완료
        </p>
      </article>;
    })}
  </div>;
}

function EmptyProgress({ onConnect }: { onConnect(): void }) {
  return <div className="course-progress-message">
    <strong>지금 해야 할 Todo가 없어요</strong>
    <p>이번 주 마감 일정과 미완료 지연 항목이 여기에 표시됩니다.</p>
    <button type="button" onClick={onConnect}>eCampus 일정 연동하기</button>
  </div>;
}

function clamp(value: number) {
  return Math.max(0, Math.min(100, value));
}

function formatRate(value: number) {
  return new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 1 }).format(value);
}
