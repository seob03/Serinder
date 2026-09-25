import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import DOMPurify from 'dompurify';
import { getEcampusNotices, type EcampusNotice } from '../api/ecampus';
import { EcampusSyncDialog } from '../import/EcampusSyncDialog';
import { ContextHelp } from '../shell/ContextHelp';

export function NoticesPage({ railControl }: { railControl?: ReactNode } = {}) {
  const [notices, setNotices] = useState<EcampusNotice[]>([]);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [syncDialogOpen, setSyncDialogOpen] = useState(false);
  const [courseId, setCourseId] = useState<string>('all');
  const [selectedId, setSelectedId] = useState('');
  const requestGenerationRef = useRef(0);
  const [compact, setCompact] = useState(() => window.innerWidth <= 900);
  const [detailOpen, setDetailOpen] = useState(false);
  const selectedRowRef = useRef<HTMLButtonElement | null>(null);
  const detailHeadingRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    const update = () => setCompact(window.innerWidth <= 900);
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, []);

  useEffect(() => {
    if (compact && detailOpen) detailHeadingRef.current?.focus();
    else if (compact) selectedRowRef.current?.focus({ preventScroll: true });
  }, [compact, detailOpen]);

  const loadNotices = useCallback(async (showLoading: boolean) => {
    const requestGeneration = ++requestGenerationRef.current;
    if (showLoading) setLoading(true);
    setLoadError(false);
    try {
      const result = await getEcampusNotices();
      if (requestGeneration !== requestGenerationRef.current) return;
      setNotices(result.notices);
      setLastSyncedAt(result.lastSyncedAt);
    } catch {
      if (requestGeneration === requestGenerationRef.current) setLoadError(true);
    } finally {
      if (requestGeneration === requestGenerationRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadNotices(true);
    return () => {
      requestGenerationRef.current += 1;
    };
  }, [loadNotices]);

  const courses = useMemo(() => Array.from(new Map(notices.map((notice) => [
    notice.courseId,
    { id: notice.courseId, label: notice.courseName },
  ])).values()), [notices]);
  const visibleNotices = useMemo(() => notices.filter((notice) => (
    courseId === 'all' || notice.courseId === courseId
  )), [courseId, notices]);

  useEffect(() => {
    if (visibleNotices.some((notice) => notice.id === selectedId)) return;
    setSelectedId(visibleNotices[0]?.id ?? '');
  }, [selectedId, visibleNotices]);

  const selected = visibleNotices.find((notice) => notice.id === selectedId) ?? visibleNotices[0];

  return <div className="workspace-layout notices-workspace">
    <aside className="workspace-context-panel notice-filters" aria-label="공지 필터" hidden={compact && detailOpen}>
      {railControl}
      <header className="context-panel-header">
        <div className="context-eyebrow-row">
          <p className="eyebrow">NOTICE CENTER</p>
          <ContextHelp id="notice-context-tooltip" label="공지 모음 안내">
            과목별 공지를 한곳에서 확인해 보세요.
          </ContextHelp>
        </div>
        <h1>공지 모음</h1>
      </header>
      <section className="notice-sync-panel" aria-labelledby="notice-sync-title">
        <div className="notice-sync-heading">
          <strong id="notice-sync-title">공지 연동</strong>
          <span className="notice-sync-count">{visibleNotices.length}개</span>
        </div>
        <p className="notice-sync-time">
          <span>최근 갱신</span>
          {lastSyncedAt
            ? <time dateTime={lastSyncedAt}>{formatLastSyncedAt(lastSyncedAt)}</time>
            : <strong>아직 없음</strong>}
        </p>
        <button className="notice-sync-button" type="button"
          aria-label="공지사항 갱신" onClick={() => setSyncDialogOpen(true)}>
          <svg aria-hidden="true" viewBox="0 0 24 24">
            <path d="M20 11a8 8 0 0 0-14.9-4M4 4v5h5M4 13a8 8 0 0 0 14.9 4M20 20v-5h-5" />
          </svg>
          <span>공지 갱신하기</span>
        </button>
      </section>
      <section className="notice-course-filters" aria-labelledby="notice-course-filter-title">
        <h3 id="notice-course-filter-title">강좌</h3>
        <select className="notice-course-select" aria-label="강좌 선택" value={courseId}
          onChange={(event) => setCourseId(event.target.value)}>
          <option value="all">모든 강좌</option>
          {courses.map((course) => <option key={course.id} value={course.id}>{course.label}</option>)}
        </select>
        <FilterButton label="모든 강좌" active={courseId === 'all'} onClick={() => setCourseId('all')} />
        {courses.map((course) => <FilterButton key={course.id} label={course.label}
          active={courseId === course.id} onClick={() => setCourseId(course.id)} />)}
      </section>
    </aside>

    <main className="workspace-main notice-center">
      <div className="notice-content-grid">
        <section className="notice-list" aria-label="공지 목록" hidden={compact && detailOpen}>
          {loading && <div className="workspace-empty-state" role="status">
            <strong>공지 불러오는 중</strong>
            <span>저장된 eCampus 공지를 확인하고 있어요.</span>
          </div>}
          {!loading && loadError && <div className="workspace-empty-state" role="alert">
            <strong>공지를 불러오지 못했어요.</strong>
            <span>잠시 후 페이지를 새로고침해 주세요.</span>
          </div>}
          {!loading && !loadError && visibleNotices.map((notice) => <NoticeCard key={notice.id} notice={notice}
            selected={notice.id === selected?.id}
            onSelect={(element) => { selectedRowRef.current = element; setSelectedId(notice.id); setDetailOpen(true); }} />)}
          {!loading && !loadError && visibleNotices.length === 0 && <div className="workspace-empty-state">
            <strong>{notices.length === 0 ? '저장된 공지가 없어요.' : '조건에 맞는 공지가 없어요.'}</strong>
            <span>{notices.length === 0
              ? '공지 갱신하기를 누르면 최신 공지를 받아와요.'
              : '필터를 바꾸면 다른 공지를 확인할 수 있어요.'}</span>
          </div>}
        </section>
        <div className="notice-detail-stack" hidden={compact && !detailOpen}>
          {compact && detailOpen && <button ref={detailHeadingRef} className="notice-back-button" type="button"
            aria-label="공지 목록으로 돌아가기" onClick={() => setDetailOpen(false)}>← 공지 목록</button>}
          {!loading && !loadError && selected && <NoticeDetail notice={selected} />}
        </div>
      </div>
    </main>
    <EcampusSyncDialog open={syncDialogOpen} mode="notices"
      onClose={() => setSyncDialogOpen(false)}
      onSynced={() => void loadNotices(false)} />
  </div>;
}

function FilterButton({ label, active, onClick }: {
  label: string; active: boolean; onClick(): void;
}) {
  return <button className="context-filter-button" type="button" aria-pressed={active} onClick={onClick}>
    <span>{label}</span>
  </button>;
}

function NoticeCard({ notice, selected, onSelect }: {
  notice: EcampusNotice; selected: boolean; onSelect(element: HTMLButtonElement): void;
}) {
  return <button className="notice-card" type="button" data-selected={selected} aria-pressed={selected} onClick={(event) => onSelect(event.currentTarget)}>
    <strong>{notice.title}</strong>
    <span className="notice-card-course">{notice.courseName}</span>
    <span className="notice-card-summary">{summarize(notice.body)}</span>
    <time dateTime={notice.publishedAt}>{formatDate(notice.publishedAt)}</time>
  </button>;
}

function NoticeDetail({ notice }: { notice: EcampusNotice }) {
  return <article className="notice-detail" aria-label={notice.title}>
    <header>
      <div>
        <p className="notice-detail-course">{notice.courseName}</p>
        <h2>{notice.title}</h2>
        <p>{notice.author} · <time dateTime={notice.publishedAt}>{formatDateTime(notice.publishedAt)}</time></p>
      </div>
    </header>
    <NoticeBody notice={notice} />
    <footer><a className="notice-source-link" href={notice.sourceUrl} target="_blank" rel="noreferrer">
      eCampus 원문 보기
    </a></footer>
  </article>;
}

function NoticeBody({ notice }: { notice: EcampusNotice }) {
  if (notice.bodyHtml?.trim()) {
    const sanitizedHtml = DOMPurify.sanitize(notice.bodyHtml, {
      USE_PROFILES: { html: true },
      ADD_ATTR: ['target'],
    });
    return <div className="notice-detail-body notice-detail-body-html"
      dangerouslySetInnerHTML={{ __html: sanitizedHtml }} />;
  }

  return <div className="notice-detail-body">
    {notice.body.split(/\n{2,}/).filter(Boolean)
      .map((paragraph, index) => <p key={`${index}-${paragraph}`}>{paragraph}</p>)}
  </div>;
}

function summarize(body: string) {
  const normalized = body.replace(/\s+/g, ' ').trim();
  return normalized.length > 110 ? `${normalized.slice(0, 110)}…` : normalized;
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

function formatLastSyncedAt(value: string) {
  const date = new Date(value);
  const elapsedMilliseconds = Date.now() - date.getTime();
  if (elapsedMilliseconds >= 0 && elapsedMilliseconds < 60_000) return '방금 전';
  if (elapsedMilliseconds >= 60_000 && elapsedMilliseconds < 3_600_000) {
    return `${Math.floor(elapsedMilliseconds / 60_000)}분 전`;
  }
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date);
}
