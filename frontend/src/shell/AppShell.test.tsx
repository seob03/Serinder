import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { AppShell } from './AppShell';

vi.mock('../api/ecampus', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/ecampus')>();
  return {
    ...actual,
    getEcampusLearningProgress: vi.fn().mockResolvedValue({
      available: false, courses: [], lastSyncedAt: null,
    }),
  };
});

it('switches between global workspaces and exposes the current location', () => {
  render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);

  const navigation = within(screen.getByRole('navigation', { name: '주 작업공간' }));
  const calendar = navigation.getByRole('button', { name: '캘린더' });
  const notices = navigation.getByRole('button', { name: '공지' });
  const agent = navigation.getByRole('button', { name: 'Serinder AI' });
  const integrations = screen.getByRole('button', { name: '연동 관리' });

  expect(screen.getByRole('region', { name: '주간 달력' })).toBeInTheDocument();
  expect(screen.getByLabelText('날짜 탐색')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '보관함 0' })).toBeInTheDocument();
  expect(document.querySelector('.context-description')).not.toBeInTheDocument();
  expect(calendar).toHaveAttribute('aria-current', 'page');
  expect(notices).not.toHaveAttribute('aria-current');

  expect(navigation.queryByRole('button', { name: '시간표' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '시간 배치' }));
  expect(screen.getByRole('heading', { name: '시간 미지정', level: 2 })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '보관함 0' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '반복 일정' })).toBeInTheDocument();
  expect(document.querySelector('.context-description')).not.toBeInTheDocument();
  expect(calendar).toHaveAttribute('aria-current', 'page');
  expect(screen.queryByRole('heading', { name: '반복 일정' })).not.toBeInTheDocument();

  fireEvent.click(within(document.querySelector('.calendar-workspace-header')!)
    .getByRole('button', { name: '캘린더' }));
  expect(screen.getByRole('region', { name: '주간 달력' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '반복 일정' })).toBeInTheDocument();

  fireEvent.click(notices);
  expect(screen.getByRole('heading', { name: '공지 모음', level: 1 })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '공지 모음 안내' })).toBeInTheDocument();
  expect(document.querySelector('.context-description')).not.toBeInTheDocument();
  expect(notices).toHaveAttribute('aria-current', 'page');

  fireEvent.click(agent);
  expect(screen.getByRole('heading', { name: 'Serinder AI', level: 2 })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Serinder AI 안내' })).toBeInTheDocument();
  expect(screen.getByRole('tooltip', { name: 'Serinder AI 안내 내용' }))
    .toHaveTextContent('공지와 일정에서 필요한 정보를 찾아드려요.');
  expect(document.querySelector('.context-description')).not.toBeInTheDocument();
  expect(agent).toHaveAttribute('aria-current', 'page');

  fireEvent.click(integrations);
  expect(screen.getByRole('heading', { name: '연동 관리', level: 1 })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'eCampus 일정 연결 열기' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '검색 자료 가져오기 열기' })).toBeInTheDocument();
  expect(document.querySelector('.context-description')).not.toBeInTheDocument();
  expect(integrations).toHaveAttribute('aria-current', 'page');
  expect(screen.getByText('student@serinder.dev')).toBeInTheDocument();
});

it('renders the selected Serinder logo asset in the rail brand mark', async () => {
  render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);
  await screen.findByRole('button', { name: 'eCampus 연동하기' });

  const brand = screen.getByLabelText('Serinder');
  expect(brand.querySelector('img')).toHaveAttribute('src', '/serinder-logo.svg');
  expect(brand.querySelector('img')).toHaveAttribute('alt', '');
});

it('opens integration management from the learning progress preview', async () => {
  render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);
  const integrations = screen.getByRole('button', { name: '연동 관리' });

  fireEvent.click(await screen.findByRole('button', { name: 'eCampus 연동하기' }));

  expect(screen.getByRole('heading', { name: '연동 관리', level: 1 })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'eCampus 일정 연결 열기' })).toBeInTheDocument();
  expect(integrations).toHaveAttribute('aria-current', 'page');
});

it('keeps the global navigation visible without reveal or pin controls', async () => {
  render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);
  await screen.findByRole('button', { name: 'eCampus 연동하기' });
  const shell = document.querySelector('.serinder-shell')!;
  const rail = document.querySelector('.app-rail')!;

  expect(shell).not.toHaveAttribute('data-rail-pinned');
  expect(shell).not.toHaveAttribute('data-rail-visible');
  expect(rail).not.toHaveAttribute('aria-hidden');
  expect(screen.getByRole('navigation', { name: '주 작업공간' })).toBeVisible();
  expect(screen.queryByRole('button', { name: '공통 메뉴바 열기' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /공통 메뉴바 (고정|자동 숨김)/ })).not.toBeInTheDocument();
});
