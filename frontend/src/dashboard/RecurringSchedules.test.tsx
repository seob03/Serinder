import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { RecurringSchedules } from './RecurringSchedules';

it('starts collapsed, remembers expansion, and submits an N-week relative deadline schedule', async () => {
  const onCreate = vi.fn().mockResolvedValue(undefined);
  render(<RecurringSchedules schedules={[]} onCreate={onCreate} onUpdate={vi.fn()} onDelete={vi.fn()} />);

  expect(screen.queryByRole('button', { name: '새 반복 일정' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '반복 일정 펼치기' }));
  expect(localStorage.getItem('serinder.recurring-schedules-expanded')).toBe('true');
  fireEvent.click(screen.getByRole('button', { name: '새 반복 일정' }));

  fireEvent.change(screen.getByLabelText('반복 일정 이름'), { target: { value: 'K-MOOC 물리학' } });
  fireEvent.change(screen.getByLabelText('첫 시작 날짜'), { target: { value: '2026-09-01' } });
  fireEvent.change(screen.getByLabelText('반복 주기'), { target: { value: '2' } });
  fireEvent.change(screen.getByLabelText('반복 종료 날짜'), { target: { value: '2026-12-01' } });
  fireEvent.change(screen.getByLabelText('상대 마감 값'), { target: { value: '3' } });
  fireEvent.change(screen.getByLabelText('상대 마감 단위'), { target: { value: 'DAY' } });
  fireEvent.click(screen.getByRole('button', { name: '반복 일정 저장' }));

  await waitFor(() => expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({
    baseTitle: 'K-MOOC 물리학',
    firstDate: '2026-09-01',
    intervalWeeks: 2,
    repeatUntil: '2026-12-01',
    deadlineMode: 'RELATIVE',
    relativeAmount: 3,
    relativeUnit: 'DAY',
    fixedDeadline: null,
  })));
});

it('edits and deletes a fixed-deadline schedule', async () => {
  const schedule = {
    id: 'repeat-1', baseTitle: '경제학', firstDate: '2026-09-01', intervalWeeks: 1,
    repeatUntil: '2026-10-01', deadlineMode: 'FIXED_DATE' as const,
    fixedDeadline: '2026-10-10', relativeAmount: null, relativeUnit: null,
    color: '#2563EB', important: false, note: null, occurrences: [],
  };
  localStorage.setItem('serinder.recurring-schedules-expanded', 'true');
  const onUpdate = vi.fn().mockResolvedValue(undefined);
  const onDelete = vi.fn().mockResolvedValue(undefined);
  render(<RecurringSchedules schedules={[schedule]} onCreate={vi.fn()} onUpdate={onUpdate} onDelete={onDelete} />);

  fireEvent.click(screen.getByRole('button', { name: '경제학 반복 일정 편집' }));
  fireEvent.change(screen.getByLabelText('반복 일정 이름'), { target: { value: '경제학 심화' } });
  fireEvent.click(screen.getByRole('button', { name: '반복 일정 저장' }));
  await waitFor(() => expect(onUpdate).toHaveBeenCalledWith('repeat-1', expect.objectContaining({
    baseTitle: '경제학 심화', deadlineMode: 'FIXED_DATE', fixedDeadline: '2026-10-10',
  })));

  fireEvent.click(screen.getByRole('button', { name: '경제학 반복 일정 삭제' }));
  fireEvent.click(screen.getByRole('button', { name: '삭제 확인' }));
  await waitFor(() => expect(onDelete).toHaveBeenCalledWith('repeat-1'));
});
