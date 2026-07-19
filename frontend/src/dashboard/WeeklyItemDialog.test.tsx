import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { WeeklyItemDialog } from './WeeklyItemDialog';

it('focuses its first control, traps Tab, closes with Escape, and restores focus', () => {
  const onClose = vi.fn();
  const trigger = document.createElement('button');
  trigger.textContent = '열기';
  document.body.append(trigger);
  trigger.focus();

  const { unmount } = render(<WeeklyItemDialog label="주간 일정 편집" onClose={onClose}>
    <button type="button">첫 번째</button>
    <button type="button">마지막</button>
  </WeeklyItemDialog>);

  expect(screen.getByRole('dialog', { name: '주간 일정 편집' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '첫 번째' })).toHaveFocus();
  screen.getByRole('button', { name: '마지막' }).focus();
  fireEvent.keyDown(document, { key: 'Tab' });
  expect(screen.getByRole('button', { name: '첫 번째' })).toHaveFocus();
  fireEvent.keyDown(document, { key: 'Escape' });
  expect(onClose).toHaveBeenCalledOnce();

  unmount();
  expect(trigger).toHaveFocus();
});
