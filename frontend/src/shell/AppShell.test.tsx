import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { AppShell } from './AppShell';

it('switches between global workspaces and exposes the current location', () => {
  render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);

  const navigation = within(screen.getByRole('navigation', { name: '주 작업공간' }));
  const calendar = navigation.getByRole('button', { name: '캘린더' });
  const scheduler = navigation.getByRole('button', { name: '시간표' });
  const notices = navigation.getByRole('button', { name: '공지' });
  const agent = navigation.getByRole('button', { name: 'Serinder AI' });
  const integrations = screen.getByRole('button', { name: '연동 관리' });

  expect(screen.getByRole('heading', { name: '내 캘린더', level: 2 })).toBeInTheDocument();
  expect(calendar).toHaveAttribute('aria-current', 'page');
  expect(notices).not.toHaveAttribute('aria-current');

  fireEvent.click(scheduler);
  expect(screen.getByRole('heading', { name: '미배치 Todo', level: 2 })).toBeInTheDocument();
  expect(scheduler).toHaveAttribute('aria-current', 'page');

  fireEvent.click(notices);
  expect(screen.getByRole('heading', { name: '공지 모음', level: 1 })).toBeInTheDocument();
  expect(notices).toHaveAttribute('aria-current', 'page');

  fireEvent.click(agent);
  expect(screen.getByRole('heading', { name: 'Serinder AI', level: 1 })).toBeInTheDocument();
  expect(agent).toHaveAttribute('aria-current', 'page');

  fireEvent.click(integrations);
  expect(screen.getByRole('heading', { name: '연동 관리', level: 1 })).toBeInTheDocument();
  expect(integrations).toHaveAttribute('aria-current', 'page');
  expect(screen.getByText('student@serinder.dev')).toBeInTheDocument();
});

it('renders the selected Serinder logo asset in the rail brand mark', () => {
  render(<AppShell userEmail="student@serinder.dev" onLogout={vi.fn()} />);

  const brand = screen.getByLabelText('Serinder');
  expect(brand.querySelector('img')).toHaveAttribute('src', '/serinder-logo.svg');
  expect(brand.querySelector('img')).toHaveAttribute('alt', '');
});
