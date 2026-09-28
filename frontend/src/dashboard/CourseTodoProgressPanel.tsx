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

  return <section className="course-progress-panel" aria-labelledby="course-progress-title">
    <header className="course-progress-header">
      <div>
        <span className="course-progress-source">TODO</span>
        <h2 id="course-progress-title">과목별 Todo</h2>
      </div>
      {courses && courses.length > 0
        && <span className="course-progress-course-count">{courses.length}과목</span>}
    </header>
    {failed
      ? <div className="course-progress-message" role="alert">
        <strong>진행도를 불러오지 못했어요</strong>
        <button type="button" onClick={retry}>다시 불러오기</button>
      </div>
      : courses === null
        ? <div className="course-progress-loading" role="status">Todo 진행도 불러오는 중</div>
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
    <strong>과목별 Todo가 아직 없어요</strong>
    <p>eCampus 일정을 가져오거나 개인 Todo에 과목명을 지정해 주세요.</p>
    <button type="button" onClick={onConnect}>eCampus 일정 연동하기</button>
  </div>;
}

function clamp(value: number) {
  return Math.max(0, Math.min(100, value));
}

function formatRate(value: number) {
  return new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 1 }).format(value);
}
