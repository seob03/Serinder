# Day List Drag Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace arrow-based day-list ordering with a precise drag-grip and insertion-slot interaction, and align importance checkboxes directly beside their labels.

**Architecture:** Keep the backend date-scoped reorder endpoint unchanged. Extend the frontend reorder calculation with explicit `before | after` placement, then let `TodayPanel` own transient drag state and render drop slots around otherwise unchanged schedule cards. Apply one shared inline checkbox layout rule to imported-event and Todo editors.

**Tech Stack:** React 19, TypeScript, native HTML Drag and Drop, Vitest, Testing Library, CSS

## Global Constraints

- Dragging starts only from the small `⠿` grip at the right edge of a day-list card.
- Remove all up/down arrow controls from the selected-day list.
- Render precise drop slots before the first card, between cards, and after the final card.
- Do not change the backend reorder API or database representation.
- Keep the user's existing uncommitted authentication files and `.gitignore` changes out of this work.
- Align the checkbox immediately beside `중요 일정` using inline layout with no full-width input styling.

---

### Task 1: Exact before/after reorder semantics

**Files:**
- Modify: `frontend/src/todos/todoScheduling.ts:35-47`
- Test: `frontend/src/todos/todoScheduling.test.ts:26-35`

**Interfaces:**
- Consumes: `CalendarItem[]`, Seoul date key, dragged item key, target item key.
- Produces: `type DropPlacement = 'before' | 'after'` and `reorderForDate(items, date, draggedKey, targetKey, placement)`.

- [ ] **Step 1: Write failing tests for forward, backward, and end insertion**

```ts
it('inserts a dragged item immediately before the target in either direction', () => {
  const first = todo({ id: 'first', displayOrderByDate: { '2026-07-14': 0 } });
  const middle = todo({ id: 'middle', displayOrderByDate: { '2026-07-14': 1 } });
  const last = todo({ id: 'last', displayOrderByDate: { '2026-07-14': 2 } });

  expect(reorderForDate([first, middle, last], '2026-07-14',
    'PERSONAL_TODO:first', 'PERSONAL_TODO:last', 'before').map((item) => item.id))
    .toEqual(['middle', 'first', 'last']);
  expect(reorderForDate([first, middle, last], '2026-07-14',
    'PERSONAL_TODO:last', 'PERSONAL_TODO:first', 'before').map((item) => item.id))
    .toEqual(['last', 'first', 'middle']);
});

it('inserts after the final item', () => {
  const first = todo({ id: 'first', displayOrderByDate: { '2026-07-14': 0 } });
  const middle = todo({ id: 'middle', displayOrderByDate: { '2026-07-14': 1 } });
  const last = todo({ id: 'last', displayOrderByDate: { '2026-07-14': 2 } });
  expect(reorderForDate([first, middle, last], '2026-07-14',
    'PERSONAL_TODO:first', 'PERSONAL_TODO:last', 'after').map((item) => item.id))
    .toEqual(['middle', 'last', 'first']);
});
```

- [ ] **Step 2: Run the scheduling test and verify RED**

Run: `cd frontend && npm run test:run -- todoScheduling.test.ts`

Expected: FAIL because `reorderForDate` does not accept or honor placement.

- [ ] **Step 3: Implement placement after removing the dragged item**

```ts
export type DropPlacement = 'before' | 'after';

export function reorderForDate(
  items: CalendarItem[], date: string, draggedKey: string, targetKey: string,
  placement: DropPlacement = 'before',
) {
  const ordered = sortItemsForDate(items, date);
  const from = ordered.findIndex((item) => calendarItemKey(item) === draggedKey);
  if (from < 0 || draggedKey === targetKey) return ordered;
  const [dragged] = ordered.splice(from, 1);
  const target = ordered.findIndex((item) => calendarItemKey(item) === targetKey);
  if (target < 0) return sortItemsForDate(items, date);
  ordered.splice(target + (placement === 'after' ? 1 : 0), 0, dragged);
  return ordered.map((item, displayOrder) => ({
    ...item, displayOrderByDate: { ...item.displayOrderByDate, [date]: displayOrder },
  }));
}
```

- [ ] **Step 4: Run the scheduling test and verify GREEN**

Run: `cd frontend && npm run test:run -- todoScheduling.test.ts`

Expected: all scheduling tests PASS.

- [ ] **Step 5: Commit the isolated ordering change**

```bash
git add frontend/src/todos/todoScheduling.ts frontend/src/todos/todoScheduling.test.ts
git commit -m "fix: make day-list insertion order exact"
```

### Task 2: Drag grip and visible insertion slots

**Files:**
- Modify: `frontend/src/dashboard/TodayPanel.tsx:1-61`
- Modify: `frontend/src/dashboard/DashboardPage.tsx:206-225,354-357`
- Modify: `frontend/src/dashboard/WeekBoard.tsx`
- Modify: `frontend/src/styles/app.css:150-180`
- Test: `frontend/src/dashboard/CalendarDrag.test.tsx:32-65`
- Test: `frontend/src/dashboard/DashboardPage.test.tsx`

**Interfaces:**
- Consumes: `DropPlacement` from Task 1 and existing `CALENDAR_DRAG_TYPE` item keys.
- Produces: `TodayPanel.onReorder(draggedKey, targetKey, placement)` and insertion-slot UI with `data-active` state.

- [ ] **Step 1: Replace the arrow test with failing grip and slot tests**

```tsx
it('starts ordering only from the grip and never renders arrow controls', () => {
  const dataTransfer = { setData: vi.fn(), getData: vi.fn(), effectAllowed: '', dropEffect: '' };
  render(<TodayPanel date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onReorder={vi.fn()} />);

  expect(screen.queryByRole('button', { name: /위로 이동|아래로 이동/ })).not.toBeInTheDocument();
  fireEvent.dragStart(screen.getByLabelText('첫 번째 일정 이동'), { dataTransfer });
  expect(dataTransfer.setData).toHaveBeenCalledWith('application/x-serinder-item', 'PERSONAL_TODO:first');
});

it('shows and drops into the exact insertion slot', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodayPanel date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onReorder={onReorder} />);

  const slot = screen.getByLabelText('두 번째 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-active', 'true');
  expect(screen.getByText('여기에 놓기')).toBeInTheDocument();
  fireEvent.drop(slot, { dataTransfer });
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 'PERSONAL_TODO:second', 'before');
});
```

- [ ] **Step 2: Run the focused component test and verify RED**

Run: `cd frontend && npm run test:run -- CalendarDrag.test.tsx`

Expected: FAIL because grips and insertion slots do not exist and arrow buttons still render.

- [ ] **Step 3: Add transient drag state and slot rendering**

```tsx
const [draggedKey, setDraggedKey] = useState<string | null>(null);
const [activeSlot, setActiveSlot] = useState<string | null>(null);

function DropSlot({ targetKey, placement, label }: {
  targetKey: string; placement: DropPlacement; label: string;
}) {
  const slotKey = `${placement}:${targetKey}`;
  const active = activeSlot === slotKey;
  return <li className="today-drop-slot" data-active={active} aria-label={label}
    onDragEnter={(event) => { event.preventDefault(); setActiveSlot(slotKey); }}
    onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }}
    onDrop={(event) => {
      event.preventDefault(); event.stopPropagation();
      const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
      if (source && source !== targetKey) props.onReorder?.(source, targetKey, placement);
      setDraggedKey(null); setActiveSlot(null);
    }}>
    {active && <span>여기에 놓기</span>}
  </li>;
}
```

Render one `before` slot for every ordered card and one `after` slot after the final card. Move `draggable`, `onDragStart`, and `onDragEnd` from `<li>` to a dedicated button:

```tsx
<button className="drag-grip" type="button" draggable aria-label={`${item.title} 일정 이동`}
  onDragStart={(event) => {
    const key = calendarItemKey(item);
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData(CALENDAR_DRAG_TYPE, key);
    setDraggedKey(key);
  }}
  onDragEnd={() => { setDraggedKey(null); setActiveSlot(null); }}>
  <span aria-hidden="true">⠿</span>
</button>
```

Remove both arrow buttons and the obsolete announcement state. Mark the source card with `data-dragging={draggedKey === calendarItemKey(item)}`.

- [ ] **Step 4: Pass placement through DashboardPage and retain week behavior**

```ts
async function reorderDay(
  draggedKey: string, targetKey: string, date: string, placement: DropPlacement = 'before',
) {
  // existing validation and optimistic update
  const reordered = reorderForDate(itemsForDate(items, date), date, draggedKey, targetKey, placement);
  // existing API persistence and rollback
}
```

```tsx
<TodayPanel
  onReorder={(draggedKey, targetKey, placement) =>
    void reorderDay(draggedKey, targetKey, selectedDate, placement)}
  {...otherProps}
/>
```

Keep `WeekBoard` calling `reorderDay` with the default `before` placement.

- [ ] **Step 5: Style the grip, source card, and expanding slot**

```css
.today-list li.today-item { grid-template-columns: auto minmax(0, 1fr) auto; }
.drag-grip { display: grid; place-items: center; width: 1.75rem; height: 2.25rem; padding: 0; color: var(--color-muted); background: transparent; border: 0; border-radius: 0.35rem; cursor: grab; }
.drag-grip:hover, .drag-grip:focus-visible { color: var(--color-burgundy); background: #7b233612; }
.drag-grip:active { cursor: grabbing; }
.today-item[data-dragging='true'] { opacity: 0.45; }
.today-drop-slot { display: grid; place-items: center; min-height: 0.3rem; color: var(--color-burgundy); border-top: 2px solid transparent; transition: min-height 120ms ease, border-color 120ms ease; }
.today-drop-slot[data-active='true'] { min-height: 2.1rem; border-color: var(--color-burgundy); }
.today-drop-slot span { font-size: 0.72rem; font-weight: 800; }
@media (prefers-reduced-motion: reduce) { .today-drop-slot { transition: none; } }
```

- [ ] **Step 6: Run focused tests and verify GREEN**

Run: `cd frontend && npm run test:run -- CalendarDrag.test.tsx DashboardPage.test.tsx`

Expected: all focused tests PASS.

- [ ] **Step 7: Commit the drag interaction**

```bash
git add frontend/src/dashboard/TodayPanel.tsx frontend/src/dashboard/DashboardPage.tsx frontend/src/dashboard/WeekBoard.tsx frontend/src/dashboard/CalendarDrag.test.tsx frontend/src/dashboard/DashboardPage.test.tsx frontend/src/styles/app.css
git commit -m "feat: add precise day-list drop slots"
```

### Task 3: Importance checkbox alignment and final regression

**Files:**
- Modify: `frontend/src/styles/app.css:180-205`
- Create: `frontend/src/styles/app.test.ts`
- Test: `frontend/src/dashboard/DashboardPage.test.tsx:235-250`
- Test: `frontend/src/todos/TodoEditor.test.tsx`

**Interfaces:**
- Consumes: existing `.check-label` markup in `ItemDetail` and `TodoEditor`.
- Produces: one shared inline checkbox layout with adjacent label text.

- [ ] **Step 1: Add markup assertions and a failing stylesheet contract test**

```tsx
const important = screen.getByLabelText('중요 일정');
expect(important.closest('label')).toHaveClass('check-label');
expect(important.closest('label')).toHaveTextContent(/^중요 일정$/);
```

For TodoEditor, assert `screen.getByLabelText('중요한 할 일').closest('label')` also has `check-label`.

Create `frontend/src/styles/app.test.ts`:

```ts
import { expect, it } from 'vitest';
import appCss from './app.css?raw';

it('aligns detail and editor checkbox labels inline beside their text', () => {
  expect(appCss).toMatch(/\.item-detail \.check-label,[\s\S]*\.todo-editor \.check-label[\s\S]*display:\s*inline-flex/);
  expect(appCss).toMatch(/\.item-detail \.check-label input,[\s\S]*\.todo-editor \.check-label input[\s\S]*width:\s*auto/);
});
```

- [ ] **Step 2: Run the focused tests and verify RED**

Run: `cd frontend && npm run test:run -- DashboardPage.test.tsx TodoEditor.test.tsx app.test.ts`

Expected: markup assertions PASS and `app.test.ts` FAILS because the shared `inline-flex` rule is missing.

- [ ] **Step 3: Apply a shared inline alignment rule and remove the narrower Todo-only rule**

```css
.item-detail .check-label,
.todo-editor .check-label {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  width: fit-content;
  margin-top: 0.9rem;
  line-height: 1.2;
}
.item-detail .check-label input,
.todo-editor .check-label input {
  flex: 0 0 auto;
  width: auto;
  margin: 0;
  padding: 0;
}
```

- [ ] **Step 4: Run all frontend tests and production build**

Run: `cd frontend && npm run test:run && npm run build`

Expected: 52 or more tests PASS and Vite production build succeeds.

- [ ] **Step 5: Check whitespace and ensure unrelated files remain excluded**

Run: `git diff --check && git status --short`

Expected: no whitespace errors; `.gitignore`, `frontend/src/auth/AuthPage.tsx`, `frontend/src/auth/AuthPage.test.tsx`, and `backend/src/test/java/com/serinder/auth/AuthHttpIntegrationTest.java` remain untouched and uncommitted.

- [ ] **Step 6: Commit the alignment polish**

```bash
git add frontend/src/styles/app.css frontend/src/styles/app.test.ts frontend/src/dashboard/DashboardPage.test.tsx frontend/src/todos/TodoEditor.test.tsx
git commit -m "style: align importance checkbox labels"
```
