import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { AppShell } from './AppShell';

beforeEach(() => localStorage.removeItem('serinder.app-rail-pinned'));

it('switches between global workspaces and exposes the current location', () => {
  render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);
  fireEvent.pointerEnter(screen.getByLabelText('공통 메뉴바 열기'));

  const navigation = within(screen.getByRole('navigation', { name: '주 작업공간' }));
  const calendar = navigation.getByRole('button', { name: '캘린더' });
  const notices = navigation.getByRole('button', { name: '공지' });
  const agent = navigation.getByRole('button', { name: 'Serinder AI' });
  const integrations = screen.getByRole('button', { name: '연동 관리' });

  expect(screen.getByRole('region', { name: '주간 달력' })).toBeInTheDocument();
  expect(screen.getByLabelText('날짜 탐색')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '미배치 Todo 0' })).toBeInTheDocument();
  expect(document.querySelector('.context-description')).not.toBeInTheDocument();
  expect(calendar).toHaveAttribute('aria-current', 'page');
  expect(notices).not.toHaveAttribute('aria-current');

  expect(navigation.queryByRole('button', { name: '시간표' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '시간 배치' }));
  expect(screen.getByRole('heading', { name: 'Todo 시간표', level: 2 })).toBeInTheDocument();
  expect(screen.getByRole('tooltip', { name: 'Todo 시간표 안내 내용' }))
    .toHaveTextContent('작성한 Todo를 바탕으로 한 주의 시간표를 만들 수 있어요. '
      + 'Todo를 잡고 직접 시간표에 옮겨보세요!');
  expect(document.querySelector('.context-description')).not.toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '미배치 Todo', level: 2 })).toBeInTheDocument();
  expect(calendar).toHaveAttribute('aria-current', 'page');
  expect(screen.queryByRole('heading', { name: '보관함', level: 2 })).not.toBeInTheDocument();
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

it('renders the selected Serinder logo asset in the rail brand mark', () => {
  render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);
  fireEvent.pointerEnter(screen.getByLabelText('공통 메뉴바 열기'));

  const brand = screen.getByLabelText('Serinder');
  expect(brand.querySelector('img')).toHaveAttribute('src', '/serinder-logo.svg');
  expect(brand.querySelector('img')).toHaveAttribute('alt', '');
});

it('reveals the global menu from the left edge and lets the workspace control pin it open', () => {
  const { unmount } = render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);
  const shell = document.querySelector('.serinder-shell')!;
  const layer = document.querySelector('.app-rail-layer')!;
  const rail = document.querySelector('.app-rail')!;
  const pin = screen.getByRole('button', { name: '공통 메뉴바 고정' });

  expect(pin.closest('.calendar-workspace-header')).not.toBeNull();

  expect(shell).toHaveAttribute('data-rail-pinned', 'false');
  expect(shell).toHaveAttribute('data-rail-visible', 'false');
  expect(rail).toHaveAttribute('aria-hidden', 'true');

  fireEvent.pointerEnter(screen.getByLabelText('공통 메뉴바 열기'));
  expect(shell).toHaveAttribute('data-rail-visible', 'true');
  expect(rail).toHaveAttribute('aria-hidden', 'false');

  fireEvent.pointerLeave(layer);
  expect(shell).toHaveAttribute('data-rail-visible', 'false');

  fireEvent.click(pin);
  expect(pin).toHaveAttribute('aria-pressed', 'true');
  expect(shell).toHaveAttribute('data-rail-pinned', 'true');
  expect(shell).toHaveAttribute('data-rail-visible', 'true');
  expect(localStorage.getItem('serinder.app-rail-pinned')).toBe('true');

  unmount();
  render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);
  expect(document.querySelector('.serinder-shell')).toHaveAttribute('data-rail-pinned', 'true');
  fireEvent.click(screen.getByRole('button', { name: '공통 메뉴바 자동 숨김' }));
  expect(document.querySelector('.serinder-shell')).toHaveAttribute('data-rail-pinned', 'false');
  expect(document.querySelector('.serinder-shell')).toHaveAttribute('data-rail-visible', 'false');
});

it('keeps the global menu pin control available without a contextual sidebar', () => {
  render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);

  expect(screen.getByRole('button', { name: '공통 메뉴바 고정' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '왼쪽 패널 닫기' })).not.toBeInTheDocument();
});
