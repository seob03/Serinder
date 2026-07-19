import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { StrictMode } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { WeeklyItemDialog } from './WeeklyItemDialog';

afterEach(() => document.body.replaceChildren());

it('focuses its first control, traps Tab, closes with Escape, and restores focus', async () => {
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
  await waitFor(() => expect(trigger).toHaveFocus());
});

it('returns focus to a connected date action when the opening card disappears', async () => {
  const trigger = document.createElement('button');
  trigger.textContent = '삭제될 카드';
  const fallback = document.createElement('button');
  fallback.setAttribute('aria-label', '2026년 7월 19일 새 할 일');
  document.body.append(trigger, fallback);
  trigger.focus();

  const { unmount } = render(<WeeklyItemDialog label="주간 일정 편집"
    returnFocusLabel="2026년 7월 19일 새 할 일" onClose={vi.fn()}>
    <button type="button">닫기</button>
  </WeeklyItemDialog>);
  trigger.remove();
  unmount();

  await waitFor(() => expect(fallback).toHaveFocus());
});

it('redirects Tab into the dialog if focus has moved outside it', () => {
  const outside = document.createElement('button');
  document.body.append(outside);
  render(<WeeklyItemDialog label="주간 일정 편집" onClose={vi.fn()}>
    <button type="button">첫 번째</button><button type="button">마지막</button>
  </WeeklyItemDialog>);
  outside.focus();
  fireEvent.keyDown(document, { key: 'Tab' });
  expect(screen.getByRole('button', { name: '첫 번째' })).toHaveFocus();
});

it('keeps focus inside during StrictMode effect replay and restores the original opener on close', async () => {
  const trigger = document.createElement('button');
  trigger.textContent = '원래 카드';
  document.body.append(trigger);
  trigger.focus();
  const { unmount } = render(<StrictMode><WeeklyItemDialog label="주간 일정 편집" onClose={vi.fn()}>
    <button type="button">닫기</button>
  </WeeklyItemDialog></StrictMode>);

  await new Promise((resolve) => window.setTimeout(resolve, 10));
  expect(screen.getByRole('button', { name: '닫기' })).toHaveFocus();
  unmount();
  await waitFor(() => expect(trigger).toHaveFocus());
});
