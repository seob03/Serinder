import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { CalendarModeTabs } from './CalendarModeTabs';

it('switches between month, week, and time placement as one segmented control', () => {
  const onChange = vi.fn();
  render(<CalendarModeTabs value="month" onChange={onChange} />);

  const group = screen.getByRole('group', { name: 'Todo 보기 방식' });
  expect(group).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '월간 달력' })).toHaveAttribute('aria-pressed', 'true');

  fireEvent.click(screen.getByRole('button', { name: '주간 달력' }));
  fireEvent.click(screen.getByRole('button', { name: '시간 배치' }));
  expect(onChange).toHaveBeenNthCalledWith(1, 'week');
  expect(onChange).toHaveBeenNthCalledWith(2, 'placement');
});
