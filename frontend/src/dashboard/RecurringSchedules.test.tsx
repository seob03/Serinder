import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { RecurringSchedules } from './RecurringSchedules';

it('starts collapsed, remembers expansion, and submits a weekly weekday schedule', async () => {
  const onCreate = vi.fn().mockResolvedValue(undefined);
  render(<RecurringSchedules schedules={[]} onCreate={onCreate} onUpdate={vi.fn()} onDelete={vi.fn()} />);

  expect(screen.queryByRole('button', { name: '새 반복 일정' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '반복 일정 펼치기' }));
  expect(localStorage.getItem('serinder.recurring-schedules-expanded')).toBe('true');
  fireEvent.click(screen.getByRole('button', { name: '반복 일정 추가하기' }));
  const editor = screen.getByRole('form', { name: '반복 일정 편집' });
  expect(editor.closest('.recurring-schedules')).toBeNull();
  expect(editor.parentElement?.parentElement).toBe(document.body);
  expect(within(editor).queryByText('카드 모서리에 별로 표시해요.')).not.toBeInTheDocument();
  expect(within(editor).getByText('중요 일정')).toHaveClass('important-toggle-label');
  expect(within(editor).getByLabelText('중요 일정').closest('label')?.querySelector('.important-toggle-switch'))
    .toBeInTheDocument();

  fireEvent.change(screen.getByLabelText('반복 일정 이름'), { target: { value: 'K-MOOC 물리학' } });
  fireEvent.change(screen.getByLabelText('언제부터 등록할까요?'), { target: { value: '2026-09-01' } });
  fireEvent.change(screen.getByLabelText('언제까지 등록할까요?'), { target: { value: '2026-12-01' } });
  fireEvent.click(screen.getByRole('radio', { name: '수요일' }));
  fireEvent.change(screen.getByLabelText('상대 마감 값'), { target: { value: '3' } });
  fireEvent.click(screen.getByRole('button', { name: '반복 일정 저장' }));

  await waitFor(() => expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({
    baseTitle: 'K-MOOC 물리학',
    registrationStartDate: '2026-09-01',
    registrationEndDate: '2026-12-01',
    weekday: 'WEDNESDAY',
    deadlineMode: 'RELATIVE',
    relativeAmount: 3,
    fixedDeadline: null,
  })));
});

it('edits and deletes a fixed-deadline schedule', async () => {
  const schedule = {
    id: 'repeat-1', baseTitle: '경제학', registrationStartDate: '2026-09-01',
    registrationEndDate: '2026-10-01', weekday: 'TUESDAY' as const, deadlineMode: 'FIXED_DATE' as const,
    fixedDeadline: '2026-10-10', relativeAmount: null,
    color: '#2563EB', important: false, occurrences: [],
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

it('renders recurring entries like Todo cards with only the title and weekly weekday', () => {
  localStorage.setItem('serinder.recurring-schedules-expanded', 'true');
  render(<RecurringSchedules schedules={[{
    id: 'repeat-card', baseTitle: '컴퓨터구조 온라인 강의', registrationStartDate: '2026-09-01',
    registrationEndDate: '2026-12-01', weekday: 'WEDNESDAY', deadlineMode: 'SAME_DAY',
    fixedDeadline: null, relativeAmount: null, color: '#2563EB', important: false, occurrences: [],
  }]} onCreate={vi.fn()} onUpdate={vi.fn()} onDelete={vi.fn()} />);

  const card = screen.getByRole('listitem', { name: '컴퓨터구조 온라인 강의 반복 일정' });
  expect(card).toHaveClass('today-item', 'recurring-card');
  expect(card).toHaveTextContent('컴퓨터구조 온라인 강의');
  expect(card).toHaveTextContent('매주 수요일');
  expect(card).not.toHaveTextContent('2026-09-01부터');
  expect(document.querySelector('.recurring-count')).not.toBeInTheDocument();
});

it('allows a fixed deadline after the final occurrence even when the registration period ends later', async () => {
  const onCreate = vi.fn().mockResolvedValue(undefined);
  localStorage.setItem('serinder.recurring-schedules-expanded', 'true');
  render(<RecurringSchedules schedules={[]} onCreate={onCreate} onUpdate={vi.fn()} onDelete={vi.fn()} />);

  fireEvent.click(screen.getByRole('button', { name: '반복 일정 추가하기' }));
  fireEvent.change(screen.getByLabelText('반복 일정 이름'), { target: { value: '월요일 강의' } });
  fireEvent.change(screen.getByLabelText('언제부터 등록할까요?'), { target: { value: '2026-09-01' } });
  fireEvent.change(screen.getByLabelText('언제까지 등록할까요?'), { target: { value: '2026-09-13' } });
  fireEvent.click(screen.getByRole('radio', { name: '월요일' }));
  fireEvent.click(screen.getByRole('radio', { name: '고정 날짜' }));
  const deadline = screen.getByLabelText('고정 마감 날짜');
  expect(deadline).toHaveAttribute('min', '2026-09-07');
  fireEvent.change(deadline, { target: { value: '2026-09-12' } });
  fireEvent.click(screen.getByRole('button', { name: '반복 일정 저장' }));

  await waitFor(() => expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({
    weekday: 'MONDAY', fixedDeadline: '2026-09-12',
  })));
});

it('hides the empty helper after the first recurring schedule and shows an in-list add card', () => {
  localStorage.setItem('serinder.recurring-schedules-expanded', 'true');
  render(<RecurringSchedules schedules={[{
    id: 'repeat-1', baseTitle: '자료구조', registrationStartDate: '2026-09-01',
    registrationEndDate: '2026-12-01', weekday: 'MONDAY', deadlineMode: 'SAME_DAY',
    fixedDeadline: null, relativeAmount: null, color: '#2563EB', important: false, occurrences: [],
  }]} onCreate={vi.fn()} onUpdate={vi.fn()} onDelete={vi.fn()} />);

  expect(screen.queryByText('매주 올라오는 강의를 미리 등록해 보세요.')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '반복 일정 추가하기' }))
    .toHaveClass('library-add-card');
  expect(screen.queryByRole('button', { name: '새 반복 일정' })).not.toBeInTheDocument();
});

it('shows only the add control when the expanded recurring list is empty', () => {
  localStorage.setItem('serinder.recurring-schedules-expanded', 'true');
  render(<RecurringSchedules schedules={[]} onCreate={vi.fn()} onUpdate={vi.fn()} onDelete={vi.fn()} />);

  expect(screen.queryByText('매주 올라오는 강의를 미리 등록해 보세요.')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '반복 일정 추가하기' })).toBeInTheDocument();
});
