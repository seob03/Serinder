import { afterEach, expect, it } from 'vitest';
import './app.css';

afterEach(() => document.body.replaceChildren());

it('aligns detail checkbox labels inline beside their text', () => {
  const detail = document.createElement('section');
  detail.className = 'item-detail';
  const label = document.createElement('label');
  label.className = 'check-label';
  label.innerHTML = '<input type="checkbox">중요 일정';
  detail.append(label);
  document.body.append(detail);

  expect(getComputedStyle(label).display).toBe('inline-flex');
  expect(getComputedStyle(label).alignItems).toBe('center');
  expect(getComputedStyle(label.querySelector('input')!).width).toBe('auto');
});
