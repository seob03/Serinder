import { fireEvent, render, screen, within } from '@testing-library/react';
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

it('keeps importance filtering for the notices currently displayed', async () => {
  stubNoticeResponse(NOTICES);
  render(<NoticesPage />);

  await screen.findByRole('button', { name: /수강 기간 안내/ });
  fireEvent.click(screen.getByRole('button', { name: /필수 이수 안내/ }));
  const detail = screen.getByRole('article', { name: '필수 이수 안내' });
  fireEvent.click(within(detail).getByRole('button', { name: '중요 표시' }));

  const statusFilters = within(screen.getByRole('navigation', { name: '공지 상태' }));
  fireEvent.click(statusFilters.getByRole('button', { name: /중요/ }));
  expect(screen.getByRole('button', { name: /필수 이수 안내/ })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /수강 기간 안내/ })).not.toBeInTheDocument();
});

it('shows an actionable empty state when no notices are stored', async () => {
  stubNoticeResponse([]);

  render(<NoticesPage />);

  expect(await screen.findByText('저장된 공지가 없어요.')).toBeInTheDocument();
  expect(screen.getByText(/검색 자료를 동기화하면/)).toBeInTheDocument();
});

function stubNoticeResponse(body: typeof NOTICES) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => body,
  }));
}
