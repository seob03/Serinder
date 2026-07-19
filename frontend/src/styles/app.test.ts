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

it('reserves sidebar footer space and separates today cards', () => {
  document.body.innerHTML = `
    <aside class="dashboard-sidebar">
      <div class="sidebar-scroll-content"></div><footer class="sidebar-footer"></footer>
    </aside>
    <ul class="today-list"><li class="today-item"></li><li class="today-drop-slot"></li><li class="today-item"></li></ul>`;

  expect(getComputedStyle(document.querySelector('.dashboard-sidebar')!).display).toBe('flex');
  expect(getComputedStyle(document.querySelector('.sidebar-scroll-content')!).overflowY).toBe('auto');
  expect(getComputedStyle(document.querySelector('.sidebar-footer')!).flexShrink).toBe('0');
  expect(getComputedStyle(document.querySelector('.today-drop-slot')!).minHeight).not.toBe('0px');
});
