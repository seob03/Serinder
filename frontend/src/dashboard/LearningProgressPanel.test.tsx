import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { LearningProgressPanel } from './LearningProgressPanel';

it('presents a locked learning progress preview without fake course data', () => {
  render(<LearningProgressPanel onConnect={vi.fn()} />);

  expect(screen.getByRole('region', { name: '학습 진도' })).toBeInTheDocument();
  expect(screen.getByText('eCampus')).toBeInTheDocument();
  expect(screen.getByText('eCampus 연동 후 확인할 수 있어요')).toBeInTheDocument();
  expect(screen.queryByText('자료구조')).not.toBeInTheDocument();
  expect(screen.queryByText(/\d+(?:\.\d+)?%/)).not.toBeInTheDocument();
});

it('keeps decorative progress rows out of the accessibility tree', () => {
  const { container } = render(<LearningProgressPanel onConnect={vi.fn()} />);

  expect(container.querySelector('.learning-progress-preview')).toHaveAttribute('aria-hidden', 'true');
});

it('requests eCampus connection from the locked preview', () => {
  const onConnect = vi.fn();
  render(<LearningProgressPanel onConnect={onConnect} />);

  fireEvent.click(screen.getByRole('button', { name: 'eCampus 연동하기' }));

  expect(onConnect).toHaveBeenCalledTimes(1);
});
