import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { NoticesPage } from './NoticesPage';

const NOTICES = [
  {
    id: 'ubboard:article:329690:161699',
    courseId: '31057',
    courseName: '폭력예방교육',
    title: '필수 이수 안내',
    body: '11월 30일까지 온라인으로 이수하세요.',
    bodyHtml: '<p>11월 30일까지 <strong>온라인</strong>으로 이수하세요.</p>'
      + '<img src="x" onerror="stealSession()"><script>stealSession()</script>',
    author: '인권성평등센터 관리자',
    publishedAt: '2026-04-07T08:18:00Z',
    sourceUrl: 'https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=329690&bwid=161699',
  },
  {
    id: 'ubboard:article:40:50',
    courseId: '31056',
    courseName: '온라인학습법특강',
    title: '수강 기간 안내',
    body: '8월 20일까지 모든 영상을 시청하세요.',
    author: '교육지원팀',
    publishedAt: '2026-08-01T02:00:00Z',
    sourceUrl: 'https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=40&bwid=50',
  },
];

afterEach(() => {
  vi.unstubAllGlobals();
});

it('loads stored notices and filters them by course', async () => {
  stubNoticeResponse(NOTICES);

  render(<NoticesPage />);

  expect(screen.getByRole('status')).toHaveTextContent('공지 불러오는 중');
  expect(await screen.findByRole('button', { name: /필수 이수 안내/ })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /수강 기간 안내/ })).toBeInTheDocument();
  expect(screen.queryByText('목업 데이터')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '공지 모음 안내' }))
    .toHaveAttribute('aria-describedby', 'notice-context-tooltip');
  expect(screen.getByRole('tooltip', { name: '공지 모음 안내 내용' }))
    .toHaveTextContent('과목별 공지를 한곳에서 확인해 보세요.');
  expect(screen.getByRole('heading', { name: '공지 모음', level: 1 }))
    .toBeInTheDocument();

  const refreshButton = screen.getByRole('button', { name: '공지사항 갱신' });
  const filters = screen.getByRole('complementary', { name: '공지 필터' });
  expect(refreshButton.closest('.notice-sync-panel')).toBeInTheDocument();
  expect(filters).toContainElement(refreshButton);
  expect(within(filters).getByText('2개')).toBeInTheDocument();
  expect(screen.queryByRole('navigation', { name: '공지 상태' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '중요 표시' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '폭력예방교육' }));
  expect(screen.getByRole('button', { name: /필수 이수 안내/ })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /수강 기간 안내/ })).not.toBeInTheDocument();

  const detail = screen.getByRole('article', { name: '필수 이수 안내' });
  expect(within(detail).getByText('온라인').tagName).toBe('STRONG');
  expect(detail.querySelector('script')).not.toBeInTheDocument();
  expect(detail.querySelector('img')).not.toHaveAttribute('onerror');
  expect(within(detail).getByText(/인권성평등센터 관리자/)).toBeInTheDocument();
  expect(within(detail).getByRole('link', { name: 'eCampus 원문 보기' }))
    .toHaveAttribute('href', NOTICES[0].sourceUrl);

});

it('falls back to plain text when stored html is unavailable', async () => {
  stubNoticeResponse([NOTICES[1]]);

  render(<NoticesPage />);

  const detail = await screen.findByRole('article', { name: '수강 기간 안내' });
  expect(within(detail).getByText('8월 20일까지 모든 영상을 시청하세요.'))
    .toBeInTheDocument();
});

it('shows only course filters without importance controls', async () => {
  stubNoticeResponse(NOTICES);
  render(<NoticesPage />);

  await screen.findByRole('button', { name: /수강 기간 안내/ });
  expect(screen.queryByRole('navigation', { name: '공지 상태' })).not.toBeInTheDocument();
  expect(screen.queryByLabelText('중요 공지')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /중요 표시/ })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: /필수 이수 안내/ })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /수강 기간 안내/ })).toBeInTheDocument();
});

it('shows an actionable empty state when no notices are stored', async () => {
  stubNoticeResponse([]);

  render(<NoticesPage />);

  expect(await screen.findByText('저장된 공지가 없어요.')).toBeInTheDocument();
  expect(screen.getByText('공지 갱신하기를 누르면 최신 공지를 받아와요.'))
    .toBeInTheDocument();
});

it('refreshes only notices and reloads the list immediately', async () => {
  const refreshedNotice = {
    ...NOTICES[1],
    id: 'ubboard:article:60:70',
    title: '새 학기 공지',
  };
  let noticeRequests = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(String(input), window.location.origin).pathname;
    if (path === '/api/auth/csrf') {
      return json({ token: 'csrf-token' });
    }
    if (path === '/api/ecampus/notices/sync-jobs') {
      return json({
        jobId: 'notice-job',
        type: 'NOTICES',
        status: 'COMPLETED',
        step: 'INDEXING_NOTICES',
        completedSteps: 3,
        totalSteps: 3,
        elapsedSeconds: 2,
        scheduleCount: null,
        autoRefreshEnabled: null,
        lastRefreshedAt: null,
        noticeCount: 2,
        partial: false,
        errorCode: null,
      });
    }
    if (path === '/api/ecampus/notices') {
      noticeRequests += 1;
      return json({
        notices: noticeRequests === 1 ? [NOTICES[0]] : [refreshedNotice, NOTICES[0]],
        lastSyncedAt: noticeRequests === 1
          ? '2026-08-09T07:00:00Z'
          : '2026-08-09T08:00:00Z',
      });
    }
    throw new Error(`Unexpected request: ${path}`);
  });
  vi.stubGlobal('fetch', fetchMock);
  document.cookie = 'XSRF-TOKEN=csrf-token; Path=/';

  render(<NoticesPage />);

  await screen.findByRole('button', { name: /필수 이수 안내/ });
  expect(screen.getByText('최근 갱신')).toBeInTheDocument();
  expect(document.querySelector('time[datetime="2026-08-09T07:00:00Z"]'))
    .toBeInTheDocument();

  const refreshButton = screen.getByRole('button', { name: '공지사항 갱신' });
  expect(refreshButton).toHaveTextContent('공지 갱신하기');
  expect(refreshButton.querySelector('svg[aria-hidden="true"]')).toBeInTheDocument();
  fireEvent.click(refreshButton);
  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'secret-password' },
  });
  fireEvent.click(within(screen.getByRole('dialog'))
    .getByRole('button', { name: '공지 새로고침' }));

  expect(await screen.findByText('공지를 새로 가져왔어요')).toBeInTheDocument();
  expect(await screen.findByRole('button', { name: /새 학기 공지/ }))
    .toBeInTheDocument();
  await waitFor(() => expect(noticeRequests).toBe(2));
});

function stubNoticeResponse(body: typeof NOTICES, lastSyncedAt: string | null = null) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json({
    notices: body,
    lastSyncedAt,
  })));
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

it('opens mobile detail separately and returns to the selected row without losing list position', async () => {
  vi.stubGlobal('innerWidth', 390);
  stubNoticeResponse(NOTICES);
  render(<NoticesPage />);
  const row = await screen.findByRole('button', { name: /수강 기간 안내/ });
  const list = screen.getByRole('region', { name: '공지 목록' });
  list.scrollTop = 240;
  fireEvent.click(row);
  expect(screen.queryByRole('region', { name: '공지 목록' })).not.toBeInTheDocument();
  expect(screen.getByRole('article', { name: '수강 기간 안내' })).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: '공지 목록으로 돌아가기' }));
  expect(screen.queryByRole('article')).not.toBeInTheDocument();
  expect(screen.getByRole('region', { name: '공지 목록' }).scrollTop).toBe(240);
  expect(row).toHaveFocus();
});
