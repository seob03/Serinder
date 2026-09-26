import { afterEach, expect, it } from 'vitest';
import './app.css';
import appCss from './app.css?raw';
import calendarCss from '../dashboard/calendar-refresh.css?raw';
import schedulerCss from '../scheduler/scheduler-refresh.css?raw';

afterEach(() => document.body.replaceChildren());

it('uses a two-column desktop workspace and a collapsible mobile mini calendar', () => {
  expect(calendarCss).toMatch(/\.dashboard-layout\.calendar-sidebar-free\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/s);
  expect(calendarCss).toMatch(/\.unified-calendar-workspace\s*\{[^}]*grid-template-columns:\s*280px\s+minmax\(0,\s*1fr\)[^}]*margin:0;/s);
  expect(calendarCss).toMatch(/@media\s*\(max-width:\s*720px\)[\s\S]*\.unified-calendar-workspace\s*\{[^}]*grid-template-columns:\s*1fr/s);
});

it('keeps calendar navigation visible while the weekly agenda scrolls', () => {
  expect(calendarCss).toMatch(/\.calendar-workspace-header\s*\{[^}]*position:sticky;[^}]*top:0;[^}]*z-index:40;/s);
  expect(calendarCss).toMatch(/\.unified-calendar-workspace\s*\{[^}]*gap:32px;/s);
  expect(calendarCss).toMatch(/\.mini-calendar-panel\s*\{[^}]*position:sticky;[^}]*top:80px;/s);
  expect(schedulerCss).toMatch(/\.scheduler-page>\.calendar-workspace-header\s*\{[^}]*position:sticky;[^}]*top:0;/s);
  expect(calendarCss).toMatch(/@media\s*\(max-width:\s*720px\)[\s\S]*\.mini-calendar-panel\s*\{[^}]*position:static;/s);
});

it('uses text-only today emphasis and a soft band for the visible week', () => {
  expect(calendarCss).toMatch(/\.mini-calendar-grid button\.is-today\s*\{[^}]*background:transparent;[^}]*color:#7b2336;[^}]*font-weight:700;[^}]*box-shadow:none/s);
  expect(calendarCss).toMatch(/\.mini-calendar-grid \[role='gridcell'\]\.is-visible-week\s*\{[^}]*background:#f3f3f5;[^}]*animation:mini-week-enter 180ms/s);
  expect(calendarCss).toMatch(/\.is-visible-week\.is-week-start\s*\{[^}]*border-radius:8px 0 0 8px/s);
  expect(calendarCss).toMatch(/\.is-visible-week\.is-week-end\s*\{[^}]*border-radius:0 8px 8px 0/s);
});

it('uses restrained line and type cues for selected calendar dates', () => {
  expect(calendarCss).toMatch(/\.mini-calendar-grid button\[aria-pressed='true'\]\s*\{[^}]*background:#fff;[^}]*box-shadow:inset 0 0 0 1px/s);
  expect(calendarCss).toMatch(/\.week-date-strip button\[aria-pressed='true'\]\s*\{[^}]*background:#fff;[^}]*box-shadow:inset 0 -2px 0/s);
  expect(calendarCss).toMatch(/\.week-agenda \.week-day\.selected-day\s*\{[^}]*background:transparent;[^}]*box-shadow:none/s);
});

it('marks the selected agenda date with a compact high-contrast badge', () => {
  expect(calendarCss).toMatch(/\.week-agenda \.week-day\.selected-day \.day-number\s*\{[^}]*color:#fff;[^}]*background:#7b2336;[^}]*border-radius:[^;}]+;/s);
});

it('keeps agenda date typography identical with or without Todos', () => {
  expect(calendarCss).toMatch(/\.week-agenda \.week-day-header \.day-number\s*\{[^}]*font-size:15px/s);
  expect(calendarCss).not.toMatch(/\.week-agenda \.week-day\.is-empty \.week-day-header \.day-number/);
});

it('wraps long course names instead of truncating them', () => {
  expect(appCss).toMatch(/\.todo-card-leading \.course-name\s*\{[^}]*max-width:\s*none;[^}]*overflow:\s*visible;[^}]*white-space:\s*normal;[^}]*overflow-wrap:\s*anywhere;/s);
  expect(appCss).toMatch(/\.scheduler-unplanned-card span\s*\{[^}]*max-width:\s*100%;[^}]*overflow:\s*visible;[^}]*white-space:\s*normal;[^}]*overflow-wrap:\s*anywhere;/s);
  expect(calendarCss).not.toMatch(/\.week-agenda \.today-item-content \.course-name\s*\{[^}]*(?:text-overflow:\s*ellipsis|max-width:\s*130px)/s);
  expect(calendarCss).not.toMatch(/\.todo-library-flat-list \.course-name\s*\{[^}]*(?:text-overflow:\s*ellipsis|max-width:\s*110px)/s);
});

it('uses a custom completion control and a subdued completed-card state', () => {
  expect(appCss).toMatch(/\.todo-complete-control>input\s*\{[^}]*position:\s*absolute;/s);
  expect(appCss).toMatch(/\.todo-complete-control>input\s*\{[^}]*appearance:\s*none;/s);
  expect(appCss).toMatch(/\.todo-complete-control>span\s*\{[^}]*border:\s*2px solid #3f4146;[^}]*border-radius:\s*3px;/s);
  expect(appCss).toMatch(/\.todo-complete-control>input:checked\+span\s*\{[^}]*background:\s*#2f80ed;[^}]*border-color:\s*#2f80ed;/s);
  expect(appCss).toMatch(/\.todo-complete-control>span\s*\{[^}]*display:\s*inline-grid;[^}]*place-items:\s*center;/s);
  expect(appCss).toMatch(/\.todo-complete-control svg\s*\{[^}]*display:\s*block;[^}]*width:\s*12px;[^}]*height:\s*12px;/s);
  expect(appCss).toMatch(/\.today-item\.is-completed\s*\{[^}]*background:\s*transparent;/s);
  expect(appCss).toMatch(/\.today-item\.is-completed \.todo-card-leading::after\s*\{[^}]*left:\s*0;[^}]*right:\s*0;[^}]*top:\s*50%;[^}]*background:\s*#9da1a8;/s);
  expect(appCss).toMatch(/\.today-item\.is-completed \.todo-card-leading:has\(\.course-name\)::after\s*\{[^}]*left:\s*0\.34rem;/s);
  expect(appCss).not.toMatch(/\.today-item\.is-completed \.overflow-title-measure\s*\{[^}]*text-decoration:\s*line-through;/s);
  expect(appCss).not.toMatch(/\.today-item\.is-completed \.course-name\s*\{[^}]*text-decoration:\s*line-through;/s);
});

it('keeps course and Todo title in one natural inline flow', () => {
  expect(appCss).toMatch(/\.todo-card-leading\s*\{[^}]*display:\s*block;/s);
  expect(appCss).toMatch(/\.todo-card-leading \.course-name\s*\{[^}]*display:\s*inline;[^}]*max-width:\s*none;/s);
  expect(appCss).toMatch(/\.todo-card-leading \.overflow-title\s*\{[^}]*display:\s*inline;/s);
});

it('uses course color tags on borderless Todo rows', () => {
  expect(appCss).toMatch(/\.today-item \.todo-card-leading \.course-name\s*\{[^}]*color:\s*var\(--item-color\);[^}]*background:\s*color-mix\(in srgb, var\(--item-color\) 10%, white\);/s);
  expect(calendarCss).toMatch(/\.week-agenda \.today-item\s*\{[^}]*border:\s*0;[^}]*background:\s*transparent;/s);
  expect(calendarCss).toMatch(/\.week-agenda \.today-item\.is-completed\s*\{[^}]*background:\s*transparent;/s);
});

it('keeps compact Todo rows aligned and highlights completed rows only on hover', () => {
  expect(calendarCss).toMatch(/\.week-agenda \.today-list\s*\{[^}]*gap:\s*1px;/s);
  expect(calendarCss).toMatch(/\.week-agenda \.today-item\s*\{[^}]*align-items:\s*center;[^}]*min-height:\s*38px;/s);
  expect(calendarCss).toMatch(/\.week-agenda \.today-item\.is-completed:hover[^\{]*\{[^}]*background:\s*#f6f7f8;/s);
  expect(appCss).toMatch(/\.todo-drag-preview-host\.calendar-todo-preview \.todo-drag-preview-card\s*\{[^}]*background:\s*#fff;[^}]*border:\s*0;[^}]*box-shadow:/s);
  expect(appCss).toMatch(/\.todo-drag-preview-host\.calendar-todo-preview \.today-item-content\s*\{[^}]*display:\s*grid;[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\) auto;/s);
  expect(appCss).toMatch(/\.todo-drag-preview-host\.calendar-todo-preview \.todo-card-meta\s*\{[^}]*grid-column:\s*2;[^}]*white-space:\s*nowrap;/s);
});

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
    <div class="dashboard-left"><aside class="dashboard-sidebar">
      <div class="sidebar-scroll-content"></div><footer class="sidebar-footer"></footer>
    </aside></div>
    <ul class="today-list"><li class="today-item"></li><li class="today-drop-slot"></li><li class="today-item"></li></ul>`;

  expect(getComputedStyle(document.querySelector('.dashboard-left')!).position).toBe('sticky');
  expect(getComputedStyle(document.querySelector('.dashboard-left')!).height).toBe('100vh');
  expect(getComputedStyle(document.querySelector('.dashboard-sidebar')!).display).toBe('flex');
  expect(getComputedStyle(document.querySelector('.sidebar-scroll-content')!).overflowY).toBe('auto');
  expect(getComputedStyle(document.querySelector('.sidebar-footer')!).flexShrink).toBe('0');
  expect(parseFloat(getComputedStyle(document.querySelector('.today-list')!).gap)).toBeGreaterThan(0);
  expect(getComputedStyle(document.querySelector('.today-drop-slot')!).position).toBe('absolute');
});

it('opens Todo insertion gaps to roughly one full card height', () => {
  document.body.innerHTML = `
    <ul class="today-list" style="--drag-card-height: 76px">
      <li class="today-item"></li>
      <li class="today-drop-slot" data-visible="true" data-gap-open="true"></li>
      <li class="today-item"></li>
    </ul>
    <ul class="sidebar-todo-list">
      <li class="library-drop-slot" data-visible="true" data-gap-open="true"></li>
    </ul>`;

  expect(getComputedStyle(document.querySelector('.today-drop-slot')!).height)
    .toContain('--drag-card-height');
  expect(getComputedStyle(document.querySelector('.today-drop-slot')!).backgroundColor)
    .toBe('rgb(250, 246, 247)');
  expect(parseFloat(getComputedStyle(document.querySelector('.today-drop-slot')!).borderRadius))
    .toBeGreaterThan(0);
  expect(getComputedStyle(document.querySelector('.library-drop-slot')!).minHeight).toBe('0');
});

it('removes the duplicate home slot from layout and pointer hit testing', () => {
  document.body.innerHTML = `
    <ul class="today-list" data-dragging="true">
      <li class="today-drop-slot" data-visible="true" data-suppressed="true"></li>
      <li class="today-item"></li>
    </ul>`;

  const suppressed = getComputedStyle(document.querySelector('.today-drop-slot')!);
  expect(parseFloat(suppressed.minHeight)).toBe(0);
  expect(suppressed.pointerEvents).toBe('none');
  expect(suppressed.opacity).toBe('0');
});

it('keeps drag layout boxes fixed and renders the insertion guide as an overlay', () => {
  document.body.innerHTML = `
    <ul class="today-list" data-dragging="true" style="--drag-card-height: 76px">
      <li class="today-item" style="--preview-shift: -80px"></li>
      <li class="today-drop-slot" data-visible="true" data-gap-open="true"></li>
    </ul>
    <ul class="today-list"><li class="today-item" data-testid="settled-card"></li></ul>`;

  const list = getComputedStyle(document.querySelector('.today-list')!);
  const card = getComputedStyle(document.querySelector('.today-item')!);
  const indicator = getComputedStyle(document.querySelector('.today-drop-slot')!);
  expect(parseFloat(list.marginBottom)).toBe(0);
  expect(card.transform).toContain('--preview-shift');
  expect(card.transition).toContain('transform');
  expect(getComputedStyle(document.querySelector('[data-testid="settled-card"]')!).transition)
    .not.toContain('transform');
  expect(indicator.position).toBe('absolute');
  expect(indicator.pointerEvents).toBe('none');
});

it('animates archive card transforms only while a drag is active', () => {
  document.body.innerHTML = `
    <ul class="sidebar-todo-list" data-dragging="true">
      <li data-library-card="true"></li>
    </ul>
    <ul class="sidebar-todo-list">
      <li data-library-card="true" data-testid="settled-library-card"></li>
    </ul>`;

  expect(getComputedStyle(document.querySelector('.sidebar-todo-list[data-dragging="true"] li')!).transition)
    .toContain('transform');
  expect(getComputedStyle(document.querySelector('[data-testid="settled-library-card"]')!).transition)
    .not.toContain('transform');
});

it('shows a softly tinted full placement surface for an external Todo drop', () => {
  document.body.innerHTML = `<article class="week-day" data-drop-eligible="true" data-drop-hovered="true">
  <div class="today-drop-surface" data-external-drop-active="true">
    <div class="today-external-drop-overlay"><span>여기에 놓기</span></div>
    <ul class="today-list"><li class="today-item"></li></ul>
  </div></article>`;

  const day = getComputedStyle(document.querySelector('.week-day')!);
  const surface = getComputedStyle(document.querySelector('.today-drop-surface')!);
  const overlay = getComputedStyle(document.querySelector('.today-external-drop-overlay')!);
  const pill = getComputedStyle(document.querySelector('.today-external-drop-overlay span')!);
  expect(day.outlineStyle).toBe('none');
  expect(day.boxShadow).toBe('none');
  expect(surface.backgroundColor).toBe('rgba(0, 0, 0, 0)');
  expect(surface.position).toBe('relative');
  expect(overlay.position).toBe('absolute');
  expect(overlay.pointerEvents).toBe('none');
  expect(Number(overlay.zIndex)).toBeGreaterThan(1);
  expect(parseFloat(overlay.borderTopWidth || '0')).toBe(0);
  expect(overlay.backgroundColor).toBe('rgba(250, 246, 247, 0.9)');
  expect(parseFloat(overlay.borderRadius)).toBeGreaterThan(0);
  expect(pill.backgroundColor).not.toBe('rgba(0, 0, 0, 0)');
  expect(pill.borderStyle).toBe('solid');
});

it('does not visually highlight every archive destination while merely eligible', () => {
  document.body.innerHTML = '<div class="todo-library-root" data-drop-eligible="true" data-drop-active="false"></div>';

  const destination = getComputedStyle(document.querySelector('.todo-library-root')!);
  expect(destination.borderColor).toBe('transparent');
  expect(destination.backgroundColor).toBe('rgba(0, 0, 0, 0)');
});

it('keeps the temporary Todo title and actions on separate compact rows', () => {
  document.body.innerHTML = `
    <section class="todo-library">
      <div class="sidebar-section-title">
        <h2>임시 Todo 보관함</h2>
        <div class="todo-library-actions"><button>+ Todo</button></div>
      </div>
    </section>`;

  expect(getComputedStyle(document.querySelector('.todo-library > .sidebar-section-title')!).display).toBe('grid');
  expect(getComputedStyle(document.querySelector('.todo-library-actions')!).justifyContent).toBe('flex-end');
});

it('frames the weekly calendar with visible outer day dividers', () => {
  const weeklyGridRule = appCss.match(/\.week-grid\s*\{([^}]*)\}/)?.[1] ?? '';

  expect(weeklyGridRule).toContain('border-left: 1px solid var(--color-border)');
  expect(weeklyGridRule).toContain('border-right: 1px solid var(--color-border)');
  expect(weeklyGridRule).not.toContain('margin-right');
});

it('presents calendar integration as a polished tabbed workspace', () => {
  document.body.innerHTML = `
    <section class="integration-dialog">
      <div class="integration-tabs"><button aria-selected="true">파일</button><button>URL</button></div>
      <div class="subscription-status-card"><span class="subscription-status-dot"></span></div>
      <form class="subscription-form"><div class="subscription-input-row"><input><button></button></div></form>
    </section>`;

  expect(getComputedStyle(document.querySelector('.integration-tabs')!).display).toBe('grid');
  expect(getComputedStyle(document.querySelector('.integration-tabs button[aria-selected="true"]')!).backgroundColor).not.toBe('rgba(0, 0, 0, 0)');
  expect(getComputedStyle(document.querySelector('.subscription-status-card')!).borderTopWidth).not.toBe('0px');
  expect(getComputedStyle(document.querySelector('.subscription-input-row')!).display).toBe('grid');
});

it('presents notice refresh as a full-width sidebar action', () => {
  document.body.innerHTML = `
    <aside class="notice-filters">
      <section class="notice-sync-panel">
        <button class="notice-sync-button" aria-label="공지사항 갱신">
          <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 4v5h5"></path></svg>
          <span>공지 갱신하기</span>
        </button>
      </section>
      <section class="notice-course-filters">
        <button class="context-filter-button">모든 강좌</button>
      </section>
    </aside>`;

  const panel = getComputedStyle(document.querySelector('.notice-sync-panel')!);
  const button = getComputedStyle(document.querySelector('.notice-sync-button')!);
  const icon = getComputedStyle(document.querySelector('.notice-sync-button svg')!);
  const course = getComputedStyle(document.querySelector('.notice-course-filters .context-filter-button')!);
  expect(panel.display).toBe('grid');
  expect(button.width).toBe('100%');
  expect(course.fontSize).toBe('0.75rem');
  expect(course.paddingTop).toBe('0.625rem');
  expect(icon.fill).toBe('none');
  expect(icon.stroke).toBe('currentColor');
});

it('keeps the notice detail visible while only its body scrolls', () => {
  document.body.innerHTML = `
    <div class="notice-content-grid">
      <section class="notice-list"></section>
      <div class="notice-detail-stack">
        <article class="notice-detail"><div class="notice-detail-body"></div></article>
      </div>
    </div>`;

  const grid = getComputedStyle(document.querySelector('.notice-content-grid')!);
  const list = getComputedStyle(document.querySelector('.notice-list')!);
  const stack = getComputedStyle(document.querySelector('.notice-detail-stack')!);
  const detail = getComputedStyle(document.querySelector('.notice-detail')!);
  const body = getComputedStyle(document.querySelector('.notice-detail-body')!);
  expect(stack.position).toBe('sticky');
  expect(detail.display).toBe('grid');
  expect(detail.backgroundColor).toBe('rgba(0, 0, 0, 0)');
  expect(detail.boxShadow).toBe('none');
  expect(detail.borderLeftWidth).toBe('1px');
  expect(detail.borderRightWidth).toBe('1px');
  expect(detail.borderTopWidth).toBe('0px');
  expect(body.overflowY).toBe('auto');
  expect(list.paddingTop).toBe('0.75rem');
  expect(grid.paddingTop).toBe('0.75rem');
});

it('uses shared typography while keeping the placement introduction close to its mode tabs', () => {
  document.body.innerHTML = `
    <aside class="workspace-context-panel">
      <header class="context-panel-header"><div class="context-eyebrow-row"><p class="eyebrow">NOTICE CENTER</p>
        <button class="context-help"><span class="context-tooltip">안내 문구</span></button></div><h1>공지 모음</h1></header>
    </aside>
    <aside class="scheduler-tray"><header class="scheduler-intro context-panel-header">
      <div class="context-eyebrow-row"><p class="eyebrow">TIME TABLE</p>
        <button class="context-help"><span class="context-tooltip">안내 문구</span></button></div><h2>Todo 시간표</h2>
    </header></aside>`;

  for (const header of document.querySelectorAll('.context-panel-header')) {
    expect(getComputedStyle(header.querySelector('.eyebrow')!).fontSize).toBe('0.75rem');
    expect(getComputedStyle(header.querySelector('.eyebrow')!).color).toBe('rgb(154, 83, 99)');
    expect(getComputedStyle(header.querySelector('h1, h2')!).fontSize).toBe('1.35rem');
  }
  expect(getComputedStyle(document.querySelector('.workspace-context-panel .context-panel-header')!).marginBottom)
    .toBe('1.45rem');
  expect(getComputedStyle(document.querySelector('.scheduler-intro')!).marginBottom).toBe('0.62rem');
  expect(getComputedStyle(document.querySelector('.scheduler-tray')!).paddingLeft).toBe('1.2rem');
  expect(getComputedStyle(document.querySelector('.scheduler-tray')!).paddingRight).toBe('1.2rem');

  const tooltip = getComputedStyle(document.querySelector('.context-tooltip')!);
  expect(tooltip.backgroundColor).toBe('rgb(255, 253, 251)');
  expect(tooltip.color).toBe('rgb(59, 55, 57)');
});

it('uses the calendar sidebar background for every contextual sidebar', () => {
  document.body.innerHTML = `
    <aside class="dashboard-sidebar"></aside>
    <aside class="workspace-context-panel"></aside>
    <aside class="scheduler-tray"></aside>`;

  const calendarBackground = getComputedStyle(document.querySelector('.dashboard-sidebar')!).backgroundColor;
  expect(calendarBackground).toBe('rgb(235, 229, 222)');
  expect(getComputedStyle(document.querySelector('.workspace-context-panel')!).backgroundColor).toBe(calendarBackground);
  expect(getComputedStyle(document.querySelector('.scheduler-tray')!).backgroundColor).toBe(calendarBackground);
});

it('aligns all seven day header boundaries with the scheduler lanes and closes Saturday', () => {
  document.body.innerHTML = `
    <div class="scheduler-scroll"><div class="scheduler-surface">
      <div class="scheduler-day-headers"><span class="scheduler-header-axis"></span>${Array.from({ length: 7 }, (_, index) =>
        `<div class="${index === 6 ? 'is-last' : ''}"></div>`).join('')}</div>
      <div class="scheduler-body-grid"><div class="scheduler-time-axis"></div>
        <div class="scheduler-days">${Array.from({ length: 7 }, () => '<div class="scheduler-day-lane"></div>').join('')}</div>
      </div>
    </div></div>`;

  const headers = document.querySelectorAll('.scheduler-day-headers > div');
  for (const header of headers) {
    expect(getComputedStyle(header).borderLeftWidth).toBe('0px');
    expect(getComputedStyle(header).borderRightWidth).toBe('1px');
    expect(getComputedStyle(header).borderRightColor)
      .toBe(getComputedStyle(document.querySelector('.scheduler-day-lane')!).borderRightColor);
  }
  expect(getComputedStyle(document.querySelector('.scheduler-surface')!).display).toBe('grid');
  expect(getComputedStyle(document.querySelector('.scheduler-day-headers')!).gridTemplateColumns)
    .toBe('subgrid');
  expect(getComputedStyle(document.querySelector('.scheduler-body-grid')!).gridTemplateColumns)
    .toBe('subgrid');
  expect(getComputedStyle(document.querySelector('.scheduler-day-headers')!).gridColumn).toBe('1 / -1');
  expect(getComputedStyle(document.querySelector('.scheduler-body-grid')!).gridColumn).toBe('1 / -1');
  expect(getComputedStyle(document.querySelector('.scheduler-day-headers')!).marginRight)
    .toBe('0px');
  expect(getComputedStyle(document.querySelector('.scheduler-days')!).marginRight)
    .toBe('0px');
  expect(getComputedStyle(document.querySelector('.scheduler-day-headers')!).position).toBe('sticky');
  expect(getComputedStyle(document.querySelector('.scheduler-scroll')!).scrollbarWidth).toBe('thin');
});

it('uses one shared column grid for the scheduler header and body', () => {
  document.body.innerHTML = `
    <div class="scheduler-scroll">
      <div class="scheduler-surface">
        <div class="scheduler-day-headers"><span class="scheduler-header-axis"></span>
          ${Array.from({ length: 7 }, () => '<div></div>').join('')}
        </div>
        <div class="scheduler-body-grid">
          <div class="scheduler-time-axis"></div>
          <div class="scheduler-days">${Array.from({ length: 7 }, () => '<div class="scheduler-day-lane"></div>').join('')}</div>
        </div>
      </div>
    </div>`;

  const surface = getComputedStyle(document.querySelector('.scheduler-surface')!);
  const header = getComputedStyle(document.querySelector('.scheduler-day-headers')!);
  const body = getComputedStyle(document.querySelector('.scheduler-body-grid')!);
  const timeAxis = getComputedStyle(document.querySelector('.scheduler-body-grid .scheduler-time-axis')!);
  const days = getComputedStyle(document.querySelector('.scheduler-body-grid .scheduler-days')!);

  expect(surface.gridTemplateColumns).toBe('var(--scheduler-axis-width) repeat(7, minmax(0, 1fr))');
  expect(header.gridTemplateColumns).toBe('subgrid');
  expect(body.display).toBe('grid');
  expect(body.gridTemplateColumns).toBe('subgrid');
  expect(days.gridTemplateColumns).toBe('subgrid');
  expect(timeAxis.float).toBe('none');
  expect(days.marginLeft).toBe('0px');
});

it('uses the same visual typography for 30-minute and longer schedule blocks', () => {
  document.body.innerHTML = `
    <article class="scheduler-block"><div class="scheduler-block-topline"><span>08:00</span><em>D-1</em></div>
      <strong>긴 일정</strong><small>과목</small></article>
    <article class="scheduler-block is-half-hour"><div class="scheduler-block-topline"><span>08:00</span><em>D-1</em></div>
      <strong>30분 일정</strong><small>과목</small></article>`;

  const [longTitle, compactTitle] = document.querySelectorAll('.scheduler-block > strong');
  expect(getComputedStyle(compactTitle).fontSize).toBe(getComputedStyle(longTitle).fontSize);
  expect(getComputedStyle(document.querySelector('.scheduler-block.is-half-hour')!).paddingTop)
    .toBe(getComputedStyle(document.querySelector('.scheduler-block:not(.is-half-hour)')!).paddingTop);
});

it('uses the scheduler toggle design and aligned vertical position for both sidebars', () => {
  document.body.innerHTML = `
    <button class="panel-toggle panel-toggle-left"></button>
    <button class="panel-toggle panel-toggle-left panel-bookmark"></button>
    <button class="scheduler-tray-toggle"></button>
    <aside class="scheduler-tray is-collapsed"><button class="scheduler-tray-toggle"></button></aside>`;

  const calendarClose = getComputedStyle(document.querySelector('.panel-toggle-left:not(.panel-bookmark)')!);
  const calendarOpen = getComputedStyle(document.querySelector('.panel-bookmark')!);
  const schedulerClose = getComputedStyle(document.querySelector('body > .scheduler-tray-toggle')!);
  const schedulerOpen = getComputedStyle(document.querySelector('.scheduler-tray.is-collapsed .scheduler-tray-toggle')!);
  for (const style of [calendarClose, calendarOpen, schedulerClose, schedulerOpen]) {
    expect(style.width).toBe('1.7rem');
    expect(style.height).toBe('1.7rem');
    expect(style.top).toBe('1rem');
    expect(style.borderRadius).toBe('999px');
  }
});

it('gives weekly focus one full-width track and keeps the add control compact', () => {
  document.body.innerHTML = `
    <div class="dashboard-layout weekly-focus"><main class="dashboard-main">
      <div class="week-grid"><article class="week-todo-column"><button class="week-add-todo">＋</button></article></div>
    </main></div>`;

  expect(getComputedStyle(document.querySelector('.weekly-focus')!).gridTemplateColumns).toBe('var(--left-panel-width) minmax(0, 1fr)');
  expect(getComputedStyle(document.querySelector('.week-grid')!).gridTemplateColumns).toBe('repeat(7, minmax(0, 1fr))');
  expect(getComputedStyle(document.querySelector('.week-grid')!).overflowX).toBe('hidden');
  expect(getComputedStyle(document.querySelector('.week-todo-column')!).display).toBe('flex');
  expect(parseFloat(getComputedStyle(document.querySelector('.week-add-todo')!).width)).toBeLessThanOrEqual(28.8);
});

it('keeps the closed calendar sidebar as a narrow toggle rail without overlaying the calendar', () => {
  document.body.innerHTML = `
    <div class="dashboard-layout left-panel-closed">
      <aside class="dashboard-left"><button class="panel-toggle panel-bookmark"></button></aside>
      <main></main>
    </div>`;

  expect(getComputedStyle(document.querySelector('.dashboard-layout')!).getPropertyValue('--left-panel-width').trim()).toBe('2.6rem');
  expect(getComputedStyle(document.querySelector('.panel-bookmark')!).position).toBe('absolute');
  expect(getComputedStyle(document.querySelector('.panel-bookmark')!).right).toBe('50%');
  expect(getComputedStyle(document.querySelector('.panel-bookmark')!).transform).toContain('translateX(50%)');
  expect(getComputedStyle(document.querySelector('.dashboard-left')!).overflow).toBe('hidden');
});

it('keeps date fields together in desktop editors', () => {
  document.body.innerHTML = `
    <aside class="dashboard-right"><section class="todo-editor">
      <div class="todo-date-grid"><label><input type="date"></label><label><input type="date"></label></div>
    </section></aside>`;

  expect(getComputedStyle(document.querySelector('.dashboard-right .todo-date-grid')!).gridTemplateColumns)
    .toBe('repeat(2, minmax(0, 1fr))');
  expect(parseFloat(getComputedStyle(document.querySelector('.todo-date-grid input')!).minWidth)).toBe(0);
});

it('uses a narrower monthly sidebar, wider today panel, and scroll-contained day list', () => {
  document.body.innerHTML = `
    <div class="dashboard-layout right-panel-open left-panel-open">
      <aside class="dashboard-left"></aside><main></main>
      <aside class="dashboard-right"><section class="today-panel"><div class="today-drop-surface"></div></section></aside>
    </div>`;

  const layout = getComputedStyle(document.querySelector('.dashboard-layout')!);
  expect(layout.gridTemplateColumns).toContain('var(--left-panel-width)');
  expect(layout.getPropertyValue('--right-panel-width').trim()).toBe('24rem');
  expect(getComputedStyle(document.querySelector('.today-panel')!).maxHeight).toContain('100vh');
  expect(getComputedStyle(document.querySelector('.today-drop-surface')!).overflowY).toBe('auto');
});

it('keeps color add and editor cards aligned to the same compact height', () => {
  document.body.innerHTML = `
    <button class="named-color-add-card">색상 추가하기</button>
    <div class="named-color-item named-color-item-editor">
      <div class="named-color-editor">
        <label class="named-color-picker"><input type="color"></label>
        <input class="named-color-name-input">
      </div>
    </div>`;

  const add = getComputedStyle(document.querySelector('.named-color-add-card')!);
  const editor = getComputedStyle(document.querySelector('.named-color-item-editor')!);
  const picker = getComputedStyle(document.querySelector('.named-color-picker')!);
  const input = getComputedStyle(document.querySelector('.named-color-name-input')!);
  expect(add.minHeight).toBe(editor.minHeight);
  expect(picker.height).toBe(input.height);
});

it('keeps the recurring add card visibly distinct from recurring todo cards', () => {
  document.body.innerHTML = `
    <ul class="recurring-list">
      <li class="recurring-add-card-wrap">
        <button class="library-add-card recurring-add-card">반복 일정 추가하기</button>
      </li>
    </ul>`;

  const button = getComputedStyle(document.querySelector('.recurring-add-card')!);
  expect(button.borderStyle).toBe('dashed');
  expect(button.color).toBe('var(--color-burgundy)');
  expect(appCss).toMatch(
    /\.recurring-list\s*>\s*li\.recurring-add-card-wrap\s*\{[^}]*background:\s*transparent;/,
  );
  expect(appCss).toMatch(
    /\.recurring-list\s*>\s*li\s*>\s*button\.recurring-add-card:hover,[\s\S]*?\.recurring-list\s*>\s*li\s*>\s*button\.recurring-add-card:focus-visible\s*\{[^}]*background:\s*#ffffffa8;[^}]*border-color:\s*#7b233699;/,
  );
});

it('keeps calendar drag sources in their native layout boxes', () => {
  document.body.innerHTML = `
    <ul class="today-list" data-dragging="true" style="--drag-card-height: 76px">
      <li class="today-item is-drag-source" data-drag-source="true"></li>
      <li class="today-drop-slot"></li>
      <li class="today-item" data-testid="following-card"></li>
    </ul>
    <ul class="sidebar-todo-list"><li class="is-drag-source" data-drag-source="true"></li></ul>`;

  for (const selector of ['.today-item']) {
    const style = getComputedStyle(document.querySelector(selector)!);
    expect(style.maxHeight).not.toBe('0px');
    expect(style.pointerEvents).not.toBe('none');
    expect(Number(style.opacity || '1')).toBeGreaterThan(0);
  }
  expect(getComputedStyle(document.querySelector('[data-testid="following-card"]')!).transform)
    .toContain('--preview-shift');
  expect(parseFloat(getComputedStyle(document.querySelector('.today-list')!).marginBottom)).toBe(0);
});

it('keeps the important label in the card metadata flow', () => {
  document.body.innerHTML = '<li class="today-item"><span class="important-badge"></span></li>';

  const badge = getComputedStyle(document.querySelector('.important-badge')!);
  expect(badge.position).toBe('static');
  expect(badge.display).toContain('inline-flex');
  expect(badge.boxSizing).toBe('border-box');
  expect(parseFloat(badge.height)).toBeGreaterThan(0);
  expect(parseFloat(badge.fontSize)).toBeGreaterThan(0);
});

it('keeps Todo surfaces neutral and reserves item color for the edge accent', () => {
  const itemSelectors = [
    '.today-item',
    '.sidebar-todo-list li',
    '.scheduler-unplanned-card',
    '.scheduler-block',
  ];

  for (const selector of itemSelectors) {
    const escaped = selector.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\$&');
    const blocks = [...appCss.matchAll(new RegExp(`${escaped}\\s*\\{([^}]*)\\}`, 'gs'))]
      .map((match) => match[1]);
    expect(blocks.length, selector).toBeGreaterThan(0);
    expect(blocks.some((block) => block.includes('background: var(--color-paper);')), selector)
      .toBe(true);
    expect(blocks.some((block) => block.includes('border-left: 3px solid var(--item-color);')), selector)
      .toBe(true);
    expect(blocks.every((block) => !/background:\s*color-mix/.test(block)), selector)
      .toBe(true);
  }

  expect(appCss).toMatch(/\.today-item\s*\{[^}]*border:\s*1px solid var\(--color-border\);[^}]*border-left:\s*3px solid var\(--item-color\);[^}]*border-radius:/s);
  expect(appCss).toMatch(/\.sidebar-todo-list li\s*\{[^}]*border:\s*1px solid var\(--color-border\);[^}]*border-left:\s*3px solid var\(--item-color\);[^}]*border-radius:/s);
  expect(appCss).toMatch(/\.recurring-list>li\s*\{[^}]*background:\s*var\(--color-paper\);/s);
});

it('keeps the native archive drag source interactive while visually closing its gap', () => {
  document.body.innerHTML = `
    <ul class="sidebar-todo-list" style="--library-drag-source-shift: 48px">
      <li class="is-drag-source" data-drag-source="true"></li>
      <li data-testid="following-library-card"></li>
    </ul>`;

  const source = getComputedStyle(document.querySelector('.is-drag-source')!);
  const following = getComputedStyle(document.querySelector('[data-testid="following-library-card"]')!);
  expect(source.position).not.toBe('absolute');
  expect(source.pointerEvents).not.toBe('none');
  expect(Number(source.opacity)).toBeGreaterThan(0);
  expect(following.transform).toContain('library-drag-source-shift');
});

it('keeps the collapsed recurring section header transparent', () => {
  document.body.innerHTML = `
    <section class="recurring-schedules">
      <div class="sidebar-section-title">
        <button class="recurring-section-toggle" aria-expanded="false">반복 일정</button>
      </div>
    </section>`;

  expect(getComputedStyle(document.querySelector('.recurring-section-toggle')!).backgroundColor)
    .toBe('rgba(0, 0, 0, 0)');
});

it('lays out the floating color choices in two columns with contained scrolling', () => {
  expect(appCss).toMatch(/\.named-color-popover\s*\{[^}]*position:\s*absolute[^}]*max-height:[^;}]+;[^}]*overflow-y:\s*auto/s);
  expect(appCss).toMatch(/\.named-color-list\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/s);
});

it('uses visible white add buttons with burgundy text in sidebar sections', () => {
  document.body.innerHTML = `
    <div class="todo-library-actions"><button>＋</button></div>
    <div class="sidebar-section-title"><button class="recurring-add-button">＋</button></div>`;

  for (const button of document.querySelectorAll('button')) {
    const style = getComputedStyle(button);
    expect(style.backgroundColor).toBe('rgb(255, 255, 255)');
    expect(style.color).toBe('var(--color-burgundy)');
  }
});

it('keeps recurring Todo cards vertically compact', () => {
  expect(appCss).toMatch(/\.recurring-card\s*\{[^}]*padding:\s*0;/s);
  expect(appCss).toMatch(/\.recurring-card\s*>\s*button\s*\{[^}]*padding-block:\s*0\.34rem;/s);
});

it('fills the entire color editor picker with its selected color', () => {
  document.body.innerHTML = `
    <label class="named-color-picker">
      <span class="named-color-editor-swatch"></span>
    </label>`;
  const swatch = getComputedStyle(document.querySelector('.named-color-editor-swatch')!);
  expect(swatch.position).toBe('absolute');
  expect(swatch.inset).toBe('0');
  expect(swatch.width).toBe('100%');
  expect(swatch.height).toBe('100%');
});

it('aligns the archive add menu to the full add-card width', () => {
  document.body.innerHTML = `
    <div class="library-add-control">
      <div class="library-create-menu library-add-card-menu"></div>
      <button class="library-add-card">Todo 추가하기</button>
    </div>`;

  const menu = getComputedStyle(document.querySelector('.library-add-card-menu')!);
  expect(menu.top).toBe('auto');
  expect(menu.left).toBe('0px');
  expect(menu.right).toBe('0px');
  expect(menu.width).toBe('100%');
  expect(menu.minWidth).toBe('0');
});

it('renders the inline color picker without a dashed border', () => {
  document.body.innerHTML = `
    <div class="named-color-item-editor">
      <div class="named-color-editor">
        <label class="named-color-picker"><input type="color" /></label>
      </div>
    </div>`;

  const picker = getComputedStyle(document.querySelector('.named-color-picker')!);
  expect(picker.borderStyle).not.toBe('dashed');
});

it('lays out the global rail, contextual panel, and workspace as separate layers', () => {
  document.body.innerHTML = `
    <div class="serinder-shell">
      <aside class="app-rail"><nav class="app-rail-navigation"></nav></aside>
      <div class="serinder-workspace">
        <div class="workspace-layout notices-workspace">
          <aside class="workspace-context-panel"></aside>
          <main class="workspace-main"><div class="notice-content-grid"></div></main>
        </div>
      </div>
    </div>`;

  expect(getComputedStyle(document.querySelector('.serinder-shell')!).display).toBe('grid');
  expect(getComputedStyle(document.querySelector('.serinder-shell')!).gridTemplateColumns)
    .toBe('5rem minmax(0, 1fr)');
  expect(getComputedStyle(document.querySelector('.app-rail')!).position).toBe('sticky');
  expect(getComputedStyle(document.querySelector('.app-rail')!).height).toBe('100vh');
  expect(getComputedStyle(document.querySelector('.serinder-workspace')!).gridColumnStart).toBe('2');
  expect(getComputedStyle(document.querySelector('.workspace-layout')!).gridTemplateColumns)
    .toBe('16rem minmax(0, 1fr)');
  expect(getComputedStyle(document.querySelector('.notice-content-grid')!).display).toBe('grid');
});

it('uses a fixed modern rail without legacy visibility controls', () => {
  document.body.innerHTML = `
    <div class="serinder-shell">
      <aside class="app-rail"><nav><button class="app-rail-button" aria-current="page"></button></nav></aside>
      <div class="serinder-workspace"></div>
    </div>`;

  const shell = document.querySelector('.serinder-shell')!;
  const rail = getComputedStyle(document.querySelector('.app-rail')!);
  const active = getComputedStyle(document.querySelector('.app-rail-button')!);
  expect(getComputedStyle(shell).gridTemplateColumns).toBe('5rem minmax(0, 1fr)');
  expect(rail.width).toBe('5rem');
  expect(['', 'none']).toContain(rail.transform);
  expect(rail.pointerEvents).not.toBe('none');
  expect(parseFloat(active.borderTopWidth || '0')).toBe(0);
  expect(active.backgroundColor).not.toBe('rgba(0, 0, 0, 0)');
  expect(appCss).not.toContain('.app-rail-reveal-zone');
  expect(appCss).not.toContain('.rail-visibility-toggle');
  expect(appCss).not.toContain("data-rail-pinned");
});

it('scales the weekly drag grip down and gives library titles a compact size', () => {
  document.body.innerHTML = `
    <article class="week-todo-column"><span class="drag-grip">⠿</span></article>
    <ul class="sidebar-todo-list"><li><span class="library-todo-content"><span class="overflow-title">제목</span></span></li></ul>`;

  expect(getComputedStyle(document.querySelector('.week-todo-column .drag-grip')!).fontSize).toBe('0.72rem');
  expect(getComputedStyle(document.querySelector('.library-todo-content .overflow-title')!).fontSize).toBe('0.72rem');
});

it('gives the LangGraph chat a full-height column surface', () => {
  document.body.innerHTML = `
    <section class="agent-chat-surface"><div class="agent-chat"></div></section>`;

  expect(getComputedStyle(document.querySelector('.agent-chat-surface')!).display).toBe('flex');
  expect(getComputedStyle(document.querySelector('.agent-chat')!).display).toBe('flex');
  expect(getComputedStyle(document.querySelector('.agent-chat')!).flexDirection).toBe('column');
});

it('lets the LangGraph chat use the full workspace without an extra frame margin', () => {
  document.body.innerHTML = `
    <main class="workspace-main agent-main">
      <section class="agent-chat-surface"><div class="agent-chat"></div></section>
    </main>`;

  const surface = getComputedStyle(document.querySelector('.agent-chat-surface')!);
  expect(surface.width).toBe('100%');
  expect(surface.margin).toBe('0px');
  expect(surface.padding).toBe('0px');
  expect(surface.height).toBe('auto');
});
it('keeps the AI conversation as the only scroll surface and leaves answers unframed', () => {
  document.body.innerHTML = `
    <div class="agent-workspace">
      <main class="agent-main">
        <section class="agent-chat-surface">
          <div class="agent-chat"><div class="agent-conversation"><div class="agent-message agent-user-message"></div></div></div>
        </section>
      </main>
    </div>
    <div class="agent-assistant-message"></div>`;

  expect(getComputedStyle(document.querySelector('.agent-workspace')!).height).toBe('100vh');
  expect(getComputedStyle(document.querySelector('.agent-workspace')!).overflow).toBe('hidden');
  expect(getComputedStyle(document.querySelector('.agent-main')!).height).toBe('100vh');
  expect(getComputedStyle(document.querySelector('.agent-main')!).overflow).toBe('hidden');
  expect(getComputedStyle(document.querySelector('.agent-conversation')!).overflowY).toBe('auto');
  const user = getComputedStyle(document.querySelector('.agent-user-message')!);
  expect(user.paddingTop).toBe('0.65rem');
  expect(user.paddingBottom).toBe('0.65rem');
  const assistant = getComputedStyle(document.querySelector('.agent-assistant-message')!);
  expect(assistant.backgroundColor).toBe('rgba(0, 0, 0, 0)');
  expect(assistant.border).toBe('0px');
  expect(assistant.boxShadow).toBe('none');
});
it('centers the monochrome SVG mark directly on the burgundy rail', () => {
  document.body.innerHTML = `
    <div class="app-rail-brand">
      <span><img src="/serinder-logo.svg" alt=""></span>
    </div>`;

  const mark = getComputedStyle(document.querySelector('.app-rail-brand > span')!);
  const image = getComputedStyle(document.querySelector('.app-rail-brand > span img')!);
  expect(appCss).toMatch(/\.app-rail-brand\s*\{[^}]*gap:\s*0\.1rem;/s);
  expect(mark.backgroundColor).toBe('rgba(0, 0, 0, 0)');
  expect(appCss).toMatch(/\.app-rail-brand>span\s*\{[^}]*background:\s*transparent;[^}]*border:\s*0;/s);
  expect(image.display).toBe('block');
  expect(image.width).toBe('84%');
  expect(image.height).toBe('88%');
  expect(image.objectFit).toBe('contain');
  expect(image.objectPosition).toBe('center');
  expect(image.filter).toBe('grayscale(1) brightness(0) invert(1)');
});
