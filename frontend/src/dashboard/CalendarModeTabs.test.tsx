import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { CalendarModeTabs } from './CalendarModeTabs';

it('offers one calendar workspace and one time placement workspace', () => {
  const onChange = vi.fn();
  render(<CalendarModeTabs value="calendar" onChange={onChange} />);

  const group = screen.getByRole('group', { name: 'Todo 보기 방식' });
  expect(group).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '캘린더' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByRole('button', { name: '시간 배치' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '월간 달력' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '주간 달력' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '시간 배치' }));
  expect(onChange).toHaveBeenCalledWith('placement');
});
