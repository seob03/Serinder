import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { ArchiveRestoreDialog } from './ArchiveRestoreDialog';

const item = { type: 'PERSONAL_TODO', id: 'todo-1', title: '시험 준비' } as CalendarItem;

it('requires the user-selected date before restoring an archived Todo', async () => {
  const onConfirm = vi.fn().mockResolvedValue(undefined);
  render(<ArchiveRestoreDialog item={item} initialDate="2026-09-26"
    onCancel={vi.fn()} onConfirm={onConfirm} />);

  expect(screen.getByRole('dialog', { name: '보관 해제 날짜 선택' })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('배치 날짜'), { target: { value: '2026-10-02' } });
  fireEvent.click(screen.getByRole('button', { name: '이 날짜로 이동' }));
  await waitFor(() => expect(onConfirm).toHaveBeenCalledWith('2026-10-02'));
  await waitFor(() => expect(screen.getByRole('button', { name: '이 날짜로 이동' })).toBeEnabled());
});
