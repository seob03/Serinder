import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { getEcampusLearningProgress } from '../api/ecampus';
import { LearningProgressPanel } from './LearningProgressPanel';

vi.mock('../api/ecampus', () => ({
  getEcampusLearningProgress: vi.fn(),
}));

beforeEach(() => {
  vi.mocked(getEcampusLearningProgress).mockReset();
});

it('presents a locked learning progress preview before a snapshot exists', async () => {
  vi.mocked(getEcampusLearningProgress).mockResolvedValue({
    available: false, courses: [], lastSyncedAt: null,
  });
  render(<LearningProgressPanel onConnect={vi.fn()} />);

  expect(screen.getByRole('region', { name: '학습 진도' })).toBeInTheDocument();
  expect(screen.getByText('eCampus')).toBeInTheDocument();
  expect(await screen.findByText('eCampus 연동 후 확인할 수 있어요')).toBeInTheDocument();
  expect(screen.queryByText('자료구조')).not.toBeInTheDocument();
  expect(screen.queryByText(/\d+(?:\.\d+)?%/)).not.toBeInTheDocument();
});

it('keeps decorative progress rows out of the accessibility tree', async () => {
  vi.mocked(getEcampusLearningProgress).mockResolvedValue({
    available: false, courses: [], lastSyncedAt: null,
  });
  const { container } = render(<LearningProgressPanel onConnect={vi.fn()} />);

  await screen.findByText('eCampus 연동 후 확인할 수 있어요');
  expect(container.querySelector('.learning-progress-preview')).toHaveAttribute('aria-hidden', 'true');
});

it('requests eCampus connection from the locked preview', async () => {
  vi.mocked(getEcampusLearningProgress).mockResolvedValue({
    available: false, courses: [], lastSyncedAt: null,
  });
  const onConnect = vi.fn();
  render(<LearningProgressPanel onConnect={onConnect} />);

  fireEvent.click(await screen.findByRole('button', { name: 'eCampus 연동하기' }));

  expect(onConnect).toHaveBeenCalledTimes(1);
});

it('shows every connected course as progress relative to the high-learning benchmark', async () => {
  vi.mocked(getEcampusLearningProgress).mockResolvedValue({
    available: true,
    courses: [
      { courseId: '10', courseName: '동양고전강독2', myRate: 28.6, highRate: 28.6, achievementRate: 100 },
      { courseId: '20', courseName: '현대예술의이해', myRate: 14.3, highRate: 28.6, achievementRate: 50 },
    ],
    lastSyncedAt: '2026-09-28T03:00:00Z',
  });

  render(<LearningProgressPanel onConnect={vi.fn()} />);

  expect(await screen.findByText('동양고전강독2')).toBeInTheDocument();
  expect(screen.getByText('현대예술의이해')).toBeInTheDocument();
  expect(screen.getByRole('progressbar', { name: '동양고전강독2 학습 진도' }))
    .toHaveAttribute('aria-valuenow', '100');
  expect(screen.getByRole('progressbar', { name: '현대예술의이해 학습 진도' }))
    .toHaveAttribute('aria-valuenow', '50');
  expect(screen.getAllByText('나 28.6%')).toHaveLength(1);
  expect(screen.getAllByText('고학습 28.6%')).toHaveLength(2);
  expect(screen.queryByRole('button', { name: 'eCampus 연동하기' })).not.toBeInTheDocument();
});

it('shows an empty connected state when eCampus has no progress courses', async () => {
  vi.mocked(getEcampusLearningProgress).mockResolvedValue({
    available: true, courses: [], lastSyncedAt: '2026-09-28T03:00:00Z',
  });

  render(<LearningProgressPanel onConnect={vi.fn()} />);

  expect(await screen.findByText('표시할 동영상 강좌가 없어요')).toBeInTheDocument();
});
