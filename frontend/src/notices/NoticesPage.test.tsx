import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it } from 'vitest';
import { NoticesPage } from './NoticesPage';

it('filters mock notices by read status and course', () => {
  render(<NoticesPage />);

  expect(screen.getByRole('heading', { name: '공지 모음', level: 1 })).toBeInTheDocument();
  expect(screen.getByText('목업 데이터')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /중간고사 일정 및 범위 안내/ })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /팀 프로젝트 1차 제출 안내/ })).toBeInTheDocument();

  const statusFilters = within(screen.getByRole('navigation', { name: '공지 상태' }));
  fireEvent.click(statusFilters.getByRole('button', { name: /읽지 않음/ }));
  expect(screen.getByRole('button', { name: /팀 프로젝트 1차 제출 안내/ })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /중간고사 일정 및 범위 안내/ })).not.toBeInTheDocument();

  fireEvent.click(statusFilters.getByRole('button', { name: '전체' }));
  fireEvent.click(screen.getByRole('button', { name: 'LEARNING-01' }));
  expect(screen.getByRole('button', { name: /온라인 강의 수강 기간 안내/ })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /팀 프로젝트 1차 제출 안내/ })).not.toBeInTheDocument();
});

it('opens a notice detail and keeps importance changes in local mock state', () => {
  render(<NoticesPage />);

  fireEvent.click(screen.getByRole('button', { name: /팀 프로젝트 1차 제출 안내/ }));
  const detail = screen.getByRole('article', { name: '팀 프로젝트 1차 제출 안내' });
  expect(within(detail).getByText(/API 명세와 ERD/)).toBeInTheDocument();

  const importance = within(detail).getByRole('button', { name: '중요 표시' });
  fireEvent.click(importance);
  expect(within(detail).getByRole('button', { name: '중요 표시 해제' })).toHaveAttribute('aria-pressed', 'true');

  fireEvent.click(within(screen.getByRole('navigation', { name: '공지 상태' }))
    .getByRole('button', { name: /중요/ }));
  expect(screen.getByRole('button', { name: /팀 프로젝트 1차 제출 안내/ })).toBeInTheDocument();
});
