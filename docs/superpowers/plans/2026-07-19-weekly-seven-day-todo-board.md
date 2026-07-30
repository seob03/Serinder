# Weekly Seven-Day Todo Board Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 주간 확대 화면을 좌우 패널 없는 전체 너비의 7일 Todo 보드로 바꾸고, 각 날짜에서 완료 체크·정렬·날짜 이동·상세 편집·새 Todo 생성을 제공한다.

**Architecture:** `TodayPanel`의 목록 본문을 `DayTodoList`로 추출해 월간 선택 날짜 패널과 주간 7개 컬럼이 동일한 체크·드래그 동작을 사용한다. `WeekBoard`는 7일의 헤더·진행률·목록을 렌더링하고, `DashboardPage`는 주간일 때 좌우 패널을 숨기며 상세와 편집을 `WeeklyItemDialog`로 연다.

**Tech Stack:** React 19, TypeScript, CSS Grid, HTML Drag and Drop, Vite, Vitest, Testing Library

## Global Constraints

- 주간 화면은 일·월·화·수·목·금·토 순서의 7개 컬럼을 표시한다.
- 주간 화면에서는 왼쪽 사이드바와 오른쪽 선택 날짜 패널을 모두 렌더링하지 않는다.
- 데스크톱을 우선하고 7개 컬럼의 최소 폭을 보장하며 부족한 폭은 보드 내부 가로 스크롤로 처리한다.
- 각 컬럼의 새 할 일 버튼은 작은 `＋` 아이콘 버튼으로 제공하며 접근 가능한 이름에 날짜를 포함한다.
- 월간 화면의 기존 `TodayPanel` 체크·드래그·편집 동작은 유지한다.
- 기존 완료 상태 API, Todo 날짜 이동 API, 날짜별 순서 저장 API 계약을 변경하지 않는다.
- 모든 동작 변경은 실패하는 테스트를 먼저 확인한 뒤 구현한다.

---

## File Structure

- Create: `frontend/src/dashboard/DayTodoList.tsx` — 날짜별 체크 가능한 카드, 드래그 상태와 정밀 삽입 슬롯
- Create: `frontend/src/dashboard/DayTodoList.test.tsx` — 체크·선택·빈 날짜 드롭·앞뒤 정렬 계약
- Create: `frontend/src/dashboard/WeeklyItemDialog.tsx` — 주간 전용 상세/편집 모달과 포커스 관리
- Create: `frontend/src/dashboard/WeeklyItemDialog.test.tsx` — 모달 콘텐츠, Escape, 포커스 복원
- Modify: `frontend/src/dashboard/TodayPanel.tsx` — 헤더·진행률을 유지하고 `DayTodoList` 사용
- Modify: `frontend/src/dashboard/CalendarDrag.test.tsx` — 추출 후 월간 선택 날짜 드래그 회귀 검증
- Modify: `frontend/src/dashboard/WeekBoard.tsx` — 7개의 진행률·체크박스·작은 추가 버튼·`DayTodoList` 컬럼
- Modify: `frontend/src/dashboard/DashboardPage.tsx` — 주간 전체 너비, 완료 콜백, 생성/상세 모달 연결
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx` — 주간 레이아웃·완료·생성·복원 통합 흐름
- Modify: `frontend/src/styles/app.css` — 전체 너비 주간 레이아웃, 7일 카드와 작은 추가 버튼, 편집 모달
- Modify: `frontend/src/styles/app.test.ts` — 주간 7열 최소 폭과 작은 버튼 스타일 계약

---

### Task 1: Shared DayTodoList interaction core

**Files:**
- Create: `frontend/src/dashboard/DayTodoList.tsx`
- Create: `frontend/src/dashboard/DayTodoList.test.tsx`
- Modify: `frontend/src/dashboard/TodayPanel.tsx`
- Modify: `frontend/src/dashboard/CalendarDrag.test.tsx`

**Interfaces:**
- Consumes: `CalendarItem`, `DropPlacement`, `sortItemsForDate`, `calendarItemKey`, `CALENDAR_DRAG_TYPE`
- Produces:

```ts
export interface DayTodoListProps {
  date: string;
  items: CalendarItem[];
  onToggle(item: CalendarItem): void;
  onSelect(item: CalendarItem): void;
  onDropItem?(itemKey: string): void;
  onReorder?(draggedKey: string, targetKey: string, placement: DropPlacement): void;
  className?: string;
}

export function DayTodoList(props: DayTodoListProps): JSX.Element;
```

- [ ] **Step 1: Write failing shared-list tests**

Create `DayTodoList.test.tsx` with real card interactions:

```tsx
it('checks and opens a dated todo card', () => {
  const onToggle = vi.fn();
  const onSelect = vi.fn();
  const todo = item('todo-1', '자료구조 복습');
  render(<DayTodoList date="2026-07-14" items={[todo]} onToggle={onToggle} onSelect={onSelect} />);

  fireEvent.click(screen.getByRole('checkbox', { name: '자료구조 복습 완료' }));
  expect(onToggle).toHaveBeenCalledWith(todo);
  fireEvent.click(screen.getByRole('button', { name: '자료구조 복습 일정 열기' }));
  expect(onSelect).toHaveBeenCalledWith(todo);
});

it('drops an unscheduled todo on an empty date', () => {
  const onDropItem = vi.fn();
  const dataTransfer = { getData: vi.fn().mockReturnValue('PERSONAL_TODO:todo-1'), dropEffect: '' };
  render(<DayTodoList date="2026-07-18" items={[]} onToggle={vi.fn()} onSelect={vi.fn()} onDropItem={onDropItem} />);
  fireEvent.drop(screen.getByLabelText('2026-07-18 Todo 놓기'), { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:todo-1');
});
```

Move the existing exact insertion-slot and card-half drop assertions from `CalendarDrag.test.tsx` to this test file, changing only the rendered component.

- [ ] **Step 2: Run the new test and verify RED**

Run:

```bash
cd frontend
npm run test:run -- src/dashboard/DayTodoList.test.tsx
```

Expected: FAIL because `DayTodoList` does not exist.

- [ ] **Step 3: Extract the list without changing behavior**

Move `draggedKey`, `activeSlot`, `activeCardPlacement`, `finishDrag`, `dropSlot`, `activateCardSlot`, the `today-drop-surface`, the ordered list, and `DropSlot` from `TodayPanel` into `DayTodoList.tsx`. Give the card content button a stable accessible name while retaining its visible text:

```tsx
<button className="today-item-content" type="button"
  aria-label={`${item.title} 일정 열기`} onClick={() => props.onSelect(item)}>
  <span>{item.important && <span aria-label="중요">★ </span>}{item.title} · {item.type === 'PERSONAL_TODO' ? '할 일' : item.courseName}</span>
  <small>{formatItemTimeRange(item)}</small>
</button>
```

Keep `TodayPanel` as the monthly wrapper:

```tsx
<DayTodoList date={props.date} items={props.items} onToggle={props.onToggle}
  onSelect={props.onSelect} onDropItem={props.onDropItem} onReorder={props.onReorder} />
```

- [ ] **Step 4: Verify GREEN and monthly regression coverage**

Run:

```bash
cd frontend
npm run test:run -- src/dashboard/DayTodoList.test.tsx src/dashboard/CalendarDrag.test.tsx src/dashboard/DashboardPage.test.tsx
```

Expected: all shared-list, drag, and existing dashboard tests PASS.

- [ ] **Step 5: Commit Task 1**

```bash
git add frontend/src/dashboard/DayTodoList.tsx frontend/src/dashboard/DayTodoList.test.tsx frontend/src/dashboard/TodayPanel.tsx frontend/src/dashboard/CalendarDrag.test.tsx
git commit -m "refactor: share dated todo list interactions"
```

---

### Task 2: Full-width seven-day weekly board

**Files:**
- Modify: `frontend/src/dashboard/WeekBoard.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/dashboard/CalendarDrag.test.tsx`
- Modify: `frontend/src/styles/app.css`
- Modify: `frontend/src/styles/app.test.ts`

**Interfaces:**
- Consumes: `DayTodoListProps`, `itemsForDate`, existing Dashboard mutation functions
- Extends `WeekBoardProps` with:

```ts
onToggle(item: CalendarItem): void;
onCreate(date: string): void;
onReorder?(draggedKey: string, targetKey: string, date: string, placement: DropPlacement): void;
```

- Produces: `.weekly-focus` layout and seven `.week-todo-column` regions

- [ ] **Step 1: Write failing weekly-focus integration tests**

Replace the old weekly right-panel expectation and add direct interaction assertions in `DashboardPage.test.tsx`:

```tsx
it('uses the full dashboard for seven checkable weekly todo columns', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));

  expect(screen.queryByRole('heading', { name: '세린더' })).not.toBeInTheDocument();
  expect(screen.queryByLabelText('선택 날짜 패널')).not.toBeInTheDocument();
  const week = screen.getByRole('region', { name: '주간 달력' });
  expect(within(week).getAllByRole('region', { name: /2026년 7월 .*일 할 일/ })).toHaveLength(7);
  expect(within(week).getByRole('checkbox', { name: '3주차 퀴즈 제출 완료' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '2026년 7월 14일 새 할 일' })).toHaveClass('week-add-todo');
});

it('completes an item directly in weekly focus', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));
  fireEvent.click(screen.getByRole('checkbox', { name: '3주차 퀴즈 제출 완료' }));
  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/imported-events/event-ds' && request.method === 'PATCH')).toBe(true));
});
```

Extend `CalendarDrag.test.tsx` to assert `WeekBoard.onReorder` receives the date and placement from the shared list.

- [ ] **Step 2: Run weekly tests and verify RED**

Run:

```bash
cd frontend
npm run test:run -- src/dashboard/DashboardPage.test.tsx src/dashboard/CalendarDrag.test.tsx src/styles/app.test.ts
```

Expected: FAIL because the right panel remains rendered, week cards lack checkboxes, and no small add button exists.

- [ ] **Step 3: Render DayTodoList in every WeekBoard column**

Replace the chip list with a rich column:

```tsx
<article key={key} className="week-todo-column" role="region"
  aria-label={`${year}년 ${month}월 ${day}일 할 일`}>
  <header className="week-day-header">
    <div><span>{weekdays[index]}</span><button className="day-number" type="button"
      aria-label={`${year}년 ${month}월 ${day}일 선택`}
      onClick={() => props.onSelectDate(key)}>{day}</button></div>
    <button className="week-add-todo" type="button" aria-label={`${year}년 ${month}월 ${day}일 새 할 일`}
      onClick={() => props.onCreate(key)}>＋</button>
  </header>
  <p className="week-progress-label">{completed} / {dayItems.length} 완료</p>
  <progress max={Math.max(dayItems.length, 1)} value={completed} />
  <DayTodoList date={key} items={dayItems} onToggle={props.onToggle}
    onSelect={(item) => props.onSelectItem(item, key)}
    onDropItem={(itemKey) => props.onDropItem?.(itemKey, key)}
    onReorder={(draggedKey, targetKey, placement) => props.onReorder?.(draggedKey, targetKey, key, placement)} />
</article>
```

- [ ] **Step 4: Make DashboardPage weekly layout full width**

Add a view class with this exact class expression:

```tsx
const layoutClass = calendarView === 'week'
  ? 'dashboard-layout weekly-focus'
  : `dashboard-layout ${leftPanelVisible ? 'left-panel-open' : 'left-panel-closed'} right-panel-open`;

return <><div className={layoutClass}>
```

Wrap the complete existing `<div className="dashboard-left">` node in `{calendarView === 'month' && (...)}` and do the same for the complete existing `<div className="dashboard-right">` node. Leave `<main className="dashboard-main">` unconditional between them. Close the layout with `</div>` exactly where it currently closes.

Pass `onToggle={(item) => void toggleCompletion(item)}`, `onCreate={openWeeklyCreate}`, and the four-argument `onReorder` into `WeekBoard`. Preserve `leftPanelOpen`; do not overwrite it when entering weekly focus.

- [ ] **Step 5: Add desktop-first weekly styles**

Add exact layout contracts:

```css
.dashboard-layout.weekly-focus { grid-template-columns: minmax(0, 1fr); }
.weekly-focus .dashboard-main { padding: 1.25rem; }
.week-grid { grid-template-columns: repeat(7, minmax(12rem, 1fr)); overflow-x: auto; }
.week-todo-column { min-height: calc(100vh - 8rem); padding: 0.7rem; border-right: 1px solid var(--color-border); }
.week-add-todo { display: grid; place-items: center; width: 1.8rem; height: 1.8rem; padding: 0; color: var(--color-muted); background: transparent; border: 1px solid transparent; border-radius: 50%; }
.week-add-todo:hover, .week-add-todo:focus-visible { color: var(--color-burgundy); background: #7b233612; border-color: #7b233633; }
.week-todo-column .today-item { grid-template-columns: auto minmax(0, 1fr) auto; }
```

Add a style test asserting `.weekly-focus` has one grid column, `.week-grid` has seven tracks, and `.week-add-todo` is no larger than `1.8rem`.

- [ ] **Step 6: Verify GREEN and commit Task 2**

Run:

```bash
cd frontend
npm run test:run -- src/dashboard/DashboardPage.test.tsx src/dashboard/CalendarDrag.test.tsx src/styles/app.test.ts
```

Expected: weekly focus tests PASS and existing month/week navigation tests remain green.

Commit:

```bash
git add frontend/src/dashboard/WeekBoard.tsx frontend/src/dashboard/DashboardPage.tsx frontend/src/dashboard/DashboardPage.test.tsx frontend/src/dashboard/CalendarDrag.test.tsx frontend/src/styles/app.css frontend/src/styles/app.test.ts
git commit -m "feat: expand week into seven todo columns"
```

---

### Task 3: Weekly detail and Todo editor modal

**Files:**
- Create: `frontend/src/dashboard/WeeklyItemDialog.tsx`
- Create: `frontend/src/dashboard/WeeklyItemDialog.test.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/styles/app.css`

**Interfaces:**
- Consumes: existing `ItemDetail`, `TodoEditor`, `CalendarItem`, `TodoFolder`, `TodoInput`
- Produces:

```ts
interface WeeklyItemDialogProps {
  open: boolean;
  title: string;
  onClose(): void;
  children: React.ReactNode;
}

export function WeeklyItemDialog(props: WeeklyItemDialogProps): JSX.Element | null;
```

- [ ] **Step 1: Write failing modal and dashboard-flow tests**

Create `WeeklyItemDialog.test.tsx`:

```tsx
it('closes with Escape and restores focus to the weekly trigger', async () => {
  const trigger = document.createElement('button');
  document.body.append(trigger); trigger.focus();
  const onClose = vi.fn();
  const { rerender } = render(<WeeklyItemDialog open title="7월 14일 일정 편집" onClose={onClose}><button>내부 동작</button></WeeklyItemDialog>);
  await waitFor(() => expect(screen.getByRole('dialog')).toHaveFocus());
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  expect(onClose).toHaveBeenCalled();
  rerender(<WeeklyItemDialog open={false} title="7월 14일 일정 편집" onClose={onClose}>내용</WeeklyItemDialog>);
  expect(trigger).toHaveFocus();
});
```

Add dashboard flows:

```tsx
it('opens a compact weekly editor for the date add button', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 16일 새 할 일' }));
  expect(screen.getByRole('dialog', { name: '7월 16일 새 할 일' })).toBeInTheDocument();
  expect(screen.getByLabelText('시작 날짜 및 시간')).toHaveValue(expect.stringContaining('2026-07-16'));
});

it('opens weekly item detail in a modal and returns to seven columns after close', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));
  fireEvent.click(screen.getByRole('button', { name: '3주차 퀴즈 제출 일정 열기' }));
  expect(screen.getByRole('dialog', { name: '3주차 퀴즈 제출 일정' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '닫기' }));
  expect(screen.getAllByRole('region', { name: /할 일/ })).toHaveLength(7);
});
```

- [ ] **Step 2: Run modal tests and verify RED**

Run:

```bash
cd frontend
npm run test:run -- src/dashboard/WeeklyItemDialog.test.tsx src/dashboard/DashboardPage.test.tsx
```

Expected: FAIL because the weekly modal and weekly add flow do not exist.

- [ ] **Step 3: Implement WeeklyItemDialog accessibility frame**

Use `useId`, a dialog ref, and a previous-focus ref. On open, remember `document.activeElement` and focus the dialog container (`tabIndex={-1}`); on close, restore the remembered element. Handle `Escape` and cycle `Tab` among visible enabled controls. Render:

```tsx
<div className="dialog-backdrop weekly-editor-backdrop">
  <section ref={dialogRef} className="weekly-item-dialog" role="dialog" aria-modal="true"
    aria-labelledby={titleId} tabIndex={-1} onKeyDown={handleKeyDown}>
    <h2 id={titleId} className="visually-hidden">{props.title}</h2>
    {props.children}
  </section>
</div>
```

- [ ] **Step 4: Connect weekly create/detail state in DashboardPage**

Use the existing `selectedDate`, `selectedItem`, and `creating` state. `WeekBoard.onCreate(date)` must set the date, clear the selected item, and set creating. Add these exact helpers:

```tsx
function closeWeeklyEditor() {
  setCreating(false);
  setSelectedItem(null);
}

function weeklyDialogTitle() {
  const [, month, day] = selectedDate.split('-').map(Number);
  if (creating) return `${month}월 ${day}일 새 할 일`;
  return `${selectedItem?.title ?? `${month}월 ${day}일`} 일정`;
}
```

Wrap the existing detail/editor branch with `WeeklyItemDialog` only when `calendarView === 'week'`:

```tsx
{calendarView === 'week' && (creating || selectedItem) &&
  <WeeklyItemDialog open title={weeklyDialogTitle()} onClose={closeWeeklyEditor}>
    {creating ? <TodoEditor selectedDate={selectedDate} folders={folders}
        onSave={saveTodo} onClose={closeWeeklyEditor} />
      : selectedItem?.type === 'IMPORTED_EVENT' ? <ItemDetail item={selectedItem}
          onSaveNote={saveNote} onToggleImportant={toggleImportance} onClose={closeWeeklyEditor} />
      : selectedItem?.type === 'PERSONAL_TODO' ? <TodoEditor item={selectedItem}
          selectedDate={selectedDate} folders={folders} onSave={saveTodo}
          onDelete={removeTodo} onClose={closeWeeklyEditor} />
      : null}
  </WeeklyItemDialog>}
```

After weekly Todo save, delete, or imported-note save, keep the updated weekly board in place and call `closeWeeklyEditor()`. Month behavior remains unchanged. In `saveTodo`, capture the returned item, update state, then branch on `calendarView === 'week'` to clear both modal state fields; in month retain the current selected-item behavior.

- [ ] **Step 5: Style the compact editor**

Add:

```css
.weekly-editor-backdrop { z-index: 12; }
.weekly-item-dialog { width: min(28rem, 100%); max-height: calc(100vh - 2rem); overflow-y: auto; padding: 0; border-radius: var(--radius-panel); box-shadow: 0 1.5rem 5rem #17233c52; }
.weekly-item-dialog .item-detail,
.weekly-item-dialog .todo-editor { position: static; border: 0; box-shadow: none; }
```

- [ ] **Step 6: Run complete verification**

Run:

```bash
cd frontend
npm run test:run
npm run build
git diff --check
```

Expected: all frontend tests PASS, Vite production build exits 0, and diff check prints nothing.

- [ ] **Step 7: Browser-check the desktop weekly flow**

At desktop width verify:

1. Weekly focus has no left or right panel.
2. Seven Todo columns remain readable and the board uses the available width.
3. Checkboxes complete items in place.
4. The `＋` action is visually compact and opens the correct date editor.
5. Item detail opens as a compact modal and closing returns focus to its trigger.
6. Drag insertion indicators remain precise.
7. Returning to month restores both monthly side panels.

- [ ] **Step 8: Commit Task 3**

```bash
git add frontend/src/dashboard/WeeklyItemDialog.tsx frontend/src/dashboard/WeeklyItemDialog.test.tsx frontend/src/dashboard/DashboardPage.tsx frontend/src/dashboard/DashboardPage.test.tsx frontend/src/styles/app.css
git commit -m "feat: edit weekly items without leaving the board"
```
