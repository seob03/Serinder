import { useEffect, useMemo, useState } from 'react';
import { MOCK_NOTICES, type NoticeItem } from './mockNotices';

type StatusFilter = 'all' | 'unread' | 'important';

export function NoticesPage() {
  const [status, setStatus] = useState<StatusFilter>('all');
  const [courseId, setCourseId] = useState<string>('all');
  const [selectedId, setSelectedId] = useState(MOCK_NOTICES[0].id);
  const [importantIds, setImportantIds] = useState(() => new Set(
    MOCK_NOTICES.filter((notice) => notice.important).map((notice) => notice.id),
  ));

  const courses = useMemo(() => Array.from(new Map(MOCK_NOTICES.map((notice) => [
    notice.courseId,
    { id: notice.courseId, label: notice.courseLabel },
  ])).values()), []);
  const visibleNotices = MOCK_NOTICES.filter((notice) => {
    if (courseId !== 'all' && notice.courseId !== courseId) return false;
    if (status === 'unread' && !notice.unread) return false;
    if (status === 'important' && !importantIds.has(notice.id)) return false;
    return true;
  });

  useEffect(() => {
    if (visibleNotices.some((notice) => notice.id === selectedId)) return;
    setSelectedId(visibleNotices[0]?.id ?? '');
  }, [selectedId, visibleNotices]);

  const selected = visibleNotices.find((notice) => notice.id === selectedId) ?? visibleNotices[0];

  function toggleImportant(id: string) {
    setImportantIds((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return <div className="workspace-layout notices-workspace">
    <aside className="workspace-context-panel notice-filters" aria-label="공지 필터">
      <header className="context-panel-header">
        <p className="eyebrow">NOTICE CENTER</p>
        <h2>공지 모음</h2>
        <span className="mock-badge">목업 데이터</span>
      </header>
      <nav aria-label="공지 상태">
        <FilterButton label="전체" active={status === 'all'} onClick={() => setStatus('all')} />
        <FilterButton label="읽지 않음" count={MOCK_NOTICES.filter((notice) => notice.unread).length}
          active={status === 'unread'} onClick={() => setStatus('unread')} />
        <FilterButton label="중요" count={importantIds.size}
          active={status === 'important'} onClick={() => setStatus('important')} />
      </nav>
      <div className="context-divider" />
      <section aria-labelledby="notice-course-filter-title">
        <h3 id="notice-course-filter-title">강좌</h3>
        <FilterButton label="모든 강좌" active={courseId === 'all'} onClick={() => setCourseId('all')} />
        {courses.map((course) => <FilterButton key={course.id} label={course.label}
          active={courseId === course.id} onClick={() => setCourseId(course.id)} />)}
      </section>
    </aside>

    <main className="workspace-main notice-center">
      <header className="workspace-page-header">
        <div>
          <p className="eyebrow">SEJONG ECAMPUS</p>
          <h1>공지 모음</h1>
          <p>과목별 공지를 한곳에서 훑어보고 중요한 내용만 남겨보세요.</p>
        </div>
        <span className="result-count">{visibleNotices.length}개 공지</span>
      </header>
      <div className="notice-content-grid">
        <section className="notice-list" aria-label="공지 목록">
          {visibleNotices.map((notice) => <NoticeCard key={notice.id} notice={notice}
            selected={notice.id === selected?.id} important={importantIds.has(notice.id)}
            onSelect={() => setSelectedId(notice.id)} />)}
          {visibleNotices.length === 0 && <div className="workspace-empty-state">
            <strong>조건에 맞는 공지가 없어요.</strong>
            <span>필터를 바꾸면 다른 공지를 확인할 수 있어요.</span>
          </div>}
        </section>
        {selected && <NoticeDetail notice={selected} important={importantIds.has(selected.id)}
          onToggleImportant={() => toggleImportant(selected.id)} />}
      </div>
    </main>
  </div>;
}

function FilterButton({ label, count, active, onClick }: {
  label: string; count?: number; active: boolean; onClick(): void;
}) {
  return <button className="context-filter-button" type="button" aria-pressed={active} onClick={onClick}>
    <span>{label}</span>{count !== undefined && <span className="filter-count">{count}</span>}
  </button>;
}

function NoticeCard({ notice, selected, important, onSelect }: {
  notice: NoticeItem; selected: boolean; important: boolean; onSelect(): void;
}) {
  return <button className="notice-card" type="button" data-selected={selected} onClick={onSelect}>
    <span className="notice-card-meta">
      {notice.unread && <span className="unread-dot">새 공지</span>}
      <span>{notice.category}</span>
      {important && <span aria-label="중요 공지">★</span>}
    </span>
    <strong>{notice.title}</strong>
    <span className="notice-card-course">{notice.courseName}</span>
    <span className="notice-card-summary">{notice.summary}</span>
    <time dateTime={notice.publishedAt}>{formatDate(notice.publishedAt)}</time>
  </button>;
}

function NoticeDetail({ notice, important, onToggleImportant }: {
  notice: NoticeItem; important: boolean; onToggleImportant(): void;
}) {
  return <article className="notice-detail" aria-label={notice.title}>
    <header>
      <div>
        <p className="notice-detail-course">{notice.courseName}</p>
        <h2>{notice.title}</h2>
        <p>{notice.author} · <time dateTime={notice.publishedAt}>{formatDateTime(notice.publishedAt)}</time></p>
      </div>
      <button className="notice-important-button" type="button" aria-pressed={important}
        aria-label={important ? '중요 표시 해제' : '중요 표시'} onClick={onToggleImportant}>
        <span aria-hidden="true">{important ? '★' : '☆'}</span>
      </button>
    </header>
    <div className="notice-detail-body">
      {notice.body.map((paragraph) => <p key={paragraph}>{paragraph}</p>)}
    </div>
    <footer><span className="mock-badge">화면 구성용 예시</span></footer>
  </article>;
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'short', day: 'numeric' })
    .format(new Date(value));
}

function formatDateTime(value: string) {
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul', year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit',
  }).format(new Date(value));
}
