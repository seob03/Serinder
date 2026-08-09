import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import DOMPurify from 'dompurify';
import { getEcampusNotices, type EcampusNotice } from '../api/ecampus';
import { EcampusSyncDialog } from '../import/EcampusSyncDialog';

type StatusFilter = 'all' | 'important';

export function NoticesPage() {
  const [notices, setNotices] = useState<EcampusNotice[]>([]);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [syncDialogOpen, setSyncDialogOpen] = useState(false);
  const [status, setStatus] = useState<StatusFilter>('all');
  const [courseId, setCourseId] = useState<string>('all');
  const [selectedId, setSelectedId] = useState('');
  const [importantIds, setImportantIds] = useState(() => new Set<string>());
  const requestGenerationRef = useRef(0);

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
  const visibleNotices = useMemo(() => notices.filter((notice) => {
    if (courseId !== 'all' && notice.courseId !== courseId) return false;
    return status !== 'important' || importantIds.has(notice.id);
  }), [courseId, importantIds, notices, status]);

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
      </header>
      <nav aria-label="공지 상태">
        <FilterButton label="전체" active={status === 'all'} onClick={() => setStatus('all')} />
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
        <div className="notice-header-actions">
          <span className="notice-last-synced">
            <span>최근 갱신</span>
            {lastSyncedAt
              ? <time dateTime={lastSyncedAt}>{formatLastSyncedAt(lastSyncedAt)}</time>
              : <span>아직 없음</span>}
          </span>
          <button className="notice-refresh-button" type="button"
            aria-label="공지사항 갱신" title="공지사항 갱신"
            onClick={() => setSyncDialogOpen(true)}>
            <svg aria-hidden="true" viewBox="0 0 24 24">
              <path d="M20 11a8 8 0 0 0-14.9-4M4 4v5h5M4 13a8 8 0 0 0 14.9 4M20 20v-5h-5" />
            </svg>
          </button>
          <span className="result-count">{visibleNotices.length}개 공지</span>
        </div>
      </header>
      <div className="notice-content-grid">
        <section className="notice-list" aria-label="공지 목록">
          {loading && <div className="workspace-empty-state" role="status">
            <strong>공지 불러오는 중</strong>
            <span>저장된 eCampus 공지를 확인하고 있어요.</span>
          </div>}
          {!loading && loadError && <div className="workspace-empty-state" role="alert">
            <strong>공지를 불러오지 못했어요.</strong>
            <span>잠시 후 페이지를 새로고침해 주세요.</span>
          </div>}
          {!loading && !loadError && visibleNotices.map((notice) => <NoticeCard key={notice.id} notice={notice}
            selected={notice.id === selected?.id} important={importantIds.has(notice.id)}
            onSelect={() => setSelectedId(notice.id)} />)}
          {!loading && !loadError && visibleNotices.length === 0 && <div className="workspace-empty-state">
            <strong>{notices.length === 0 ? '저장된 공지가 없어요.' : '조건에 맞는 공지가 없어요.'}</strong>
            <span>{notices.length === 0
              ? '공지 새로고침을 누르면 최신 공지가 여기에 표시돼요.'
              : '필터를 바꾸면 다른 공지를 확인할 수 있어요.'}</span>
          </div>}
        </section>
        {!loading && !loadError && selected && <NoticeDetail notice={selected} important={importantIds.has(selected.id)}
          onToggleImportant={() => toggleImportant(selected.id)} />}
      </div>
    </main>
    <EcampusSyncDialog open={syncDialogOpen} mode="notices"
      onClose={() => setSyncDialogOpen(false)}
      onSynced={() => void loadNotices(false)} />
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
  notice: EcampusNotice; selected: boolean; important: boolean; onSelect(): void;
}) {
  return <button className="notice-card" type="button" data-selected={selected} onClick={onSelect}>
    <span className="notice-card-meta">
      <span>공지</span>
      {important && <span aria-label="중요 공지">★</span>}
    </span>
    <strong>{notice.title}</strong>
    <span className="notice-card-course">{notice.courseName}</span>
    <span className="notice-card-summary">{summarize(notice.body)}</span>
    <time dateTime={notice.publishedAt}>{formatDate(notice.publishedAt)}</time>
  </button>;
}

function NoticeDetail({ notice, important, onToggleImportant }: {
  notice: EcampusNotice; important: boolean; onToggleImportant(): void;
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
