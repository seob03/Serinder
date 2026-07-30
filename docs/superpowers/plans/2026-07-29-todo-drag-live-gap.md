# Todo 드래그 실시간 삽입 간격 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Todo를 잡으면 원본 자리가 즉시 접히고, 최신 포인터 위치에 원본 카드 높이만큼 `여기에 놓기` 공간이 열리며 빠른 이동 후에도 정확한 순서로 저장되게 한다.

**Architecture:** 공통 `DayTodoList`에서 드래그 시작 시 카드 높이를 측정해 목록 CSS 변수로 전달한다. 원본 DOM은 네이티브 드래그 안정성을 위해 유지하되 레이아웃 크기를 0으로 접고, 활성 `DropSlot`은 측정 높이를 사용한다. 기존 `activeSlotRef`를 유지해 같은 렌더 프레임 안에서 빠르게 위치가 바뀌어도 마지막 삽입 인덱스로 드롭한다.

**Tech Stack:** React 19, TypeScript, CSS, Vitest, Testing Library, Playwright

## Global Constraints

- 월간 선택 날짜 목록과 주간 일곱 날짜 목록에 동일하게 적용한다.
- 활성 간격 가운데에 `여기에 놓기` 문구를 유지한다.
- Todo 보관함, 폴더, 색상 재정렬은 변경하지 않는다.
- 서버 재정렬 API는 변경하지 않는다.
- 문서 파일은 커밋하지 않는다.

---

### Task 1: 드래그 원본 접힘과 실측 간격

**Files:**
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.test.tsx`
- Modify: `frontend/src/styles/app.css`

**Interfaces:**
- Consumes: `DayTodoListProps`, `useCardAsDragPreview`, `activeSlotRef`
- Produces: `draggedCardHeight: number | null`, CSS 변수 `--drag-card-height`, 원본 상태 `data-drag-source`

- [ ] **Step 1: 원본 카드 높이와 활성 슬롯 높이를 검증하는 실패 테스트 작성**

```tsx
it('removes the dragged card from layout and opens a same-height insertion gap', () => {
  const todos = [
    item('one', '1번'),
    item('two', '2번'),
    item('three', '3번'),
    item('four', '4번'),
    item('five', '5번'),
  ];
  render(<DayTodoList date="2026-07-14" items={todos}
    onToggle={vi.fn()} onSelect={vi.fn()} />);

  const source = screen.getByRole('listitem', { name: '3번 일정' });
  vi.spyOn(source, 'getBoundingClientRect').mockReturnValue({
    top: 0, bottom: 76, left: 0, right: 300,
    width: 300, height: 76, x: 0, y: 0, toJSON: () => ({}),
  });

  fireEvent.dragStart(source, { dataTransfer });
  fireEvent.dragEnter(screen.getByLabelText('5번 일정 앞에 놓기'), { dataTransfer });

  expect(source).toHaveAttribute('data-drag-source', 'true');
  expect(source).toHaveClass('is-drag-source');
  expect(screen.getByRole('list')).toHaveStyle('--drag-card-height: 76px');
  expect(screen.getByLabelText('5번 일정 앞에 놓기')).toHaveAttribute('data-gap-open', 'true');
  expect(screen.getByText('여기에 놓기')).toBeInTheDocument();
});
```

- [ ] **Step 2: 테스트가 현재 동작에서 실패하는지 확인**

Run: `npm test -- --run src/dashboard/DayTodoList.test.tsx`

Expected: FAIL because the list does not expose `--drag-card-height` and the source card CSS does not collapse its layout.

- [ ] **Step 3: 카드 높이 측정과 상태 정리 구현**

`DayTodoList.tsx`에 `draggedCardHeight` 상태를 추가한다. `onDragStart`에서 `useCardAsDragPreview`를 먼저 호출한 다음 `event.currentTarget.getBoundingClientRect().height`를 저장한다. 목록 `<ul>`에 아래 CSS 변수를 전달하고 `finishDrag` 및 문서 전역 `drop`/`dragend` 정리에서 높이를 `null`로 초기화한다.

```tsx
const [draggedCardHeight, setDraggedCardHeight] = useState<number | null>(null);

const listStyle = draggedCardHeight === null
  ? undefined
  : { '--drag-card-height': `${draggedCardHeight}px` } as React.CSSProperties;

useCardAsDragPreview(event, 'today-list');
setDraggedCardHeight(event.currentTarget.getBoundingClientRect().height);
```

- [ ] **Step 4: 원본 접힘과 실측 삽입 간격 CSS 구현**

`app.css`에서 원본 카드가 DOM에는 남아 있지만 레이아웃 공간을 차지하지 않도록 접는다. 활성 슬롯은 고정 `4.25rem` 대신 실측 CSS 변수를 사용한다.

```css
.today-item.is-drag-source,
.today-item[data-drag-source='true'] {
  min-height: 0;
  max-height: 0;
  padding-block: 0;
  margin-block: 0;
  overflow: hidden;
  border-block-width: 0;
  opacity: 0;
}

.today-drop-slot[data-active='true'],
.today-drop-slot[data-gap-open='true'] {
  min-height: var(--drag-card-height, 4.25rem);
}
```

- [ ] **Step 5: 단위 테스트 통과 확인**

Run: `npm test -- --run src/dashboard/DayTodoList.test.tsx`

Expected: PASS

### Task 2: 빠른 이동 후 최신 삽입 위치 보장

**Files:**
- Modify: `frontend/src/dashboard/DayTodoList.test.tsx`
- Modify: `frontend/e2e/todo-drag-and-color.spec.ts`
- Modify only if the failing test requires it: `frontend/src/dashboard/DayTodoList.tsx`

**Interfaces:**
- Consumes: `setActiveInsertion(insertionIndex)`, `activeSlotRef.current`, `onReorder(draggedKey, insertionIndex)`
- Produces: rapid drag-over regression coverage for sequence `1,2,3,4,5 → 1,2,4,3,5`

- [ ] **Step 1: 여러 위치를 빠르게 통과한 뒤 마지막 위치를 사용하는 실패 회귀 테스트 작성**

```tsx
it('uses the latest insertion gap after rapid drag movement', () => {
  const onReorder = vi.fn();
  render(<DayTodoList date="2026-07-14"
    items={[item('one', '1번'), item('two', '2번'), item('three', '3번'),
      item('four', '4번'), item('five', '5번')]}
    onToggle={vi.fn()} onSelect={vi.fn()} onReorder={onReorder} />);

  const source = screen.getByRole('listitem', { name: '3번 일정' });
  fireEvent.dragStart(source, { dataTransfer });
  act(() => {
    fireEvent.dragEnter(screen.getByLabelText('2번 일정 앞에 놓기'), { dataTransfer });
    fireEvent.dragEnter(screen.getByLabelText('4번 일정 앞에 놓기'), { dataTransfer });
    const finalSlot = screen.getByLabelText('5번 일정 앞에 놓기');
    fireEvent.dragEnter(finalSlot, { dataTransfer });
    fireEvent.drop(finalSlot, { dataTransfer });
  });

  expect(onReorder).toHaveBeenCalledTimes(1);
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:three', 4);
});
```

- [ ] **Step 2: 테스트가 올바른 이유로 실패하는지 확인**

Run: `npm test -- --run src/dashboard/DayTodoList.test.tsx`

Expected: FAIL only if stale insertion state is still used. If it already passes, retain it as regression coverage and do not add unnecessary production code.

- [ ] **Step 3: 필요한 경우 최신 참조값 사용을 최소 수정**

`setActiveInsertion`이 상태와 `activeSlotRef.current`를 같은 호출에서 갱신하는 구조를 유지하고, `dropSlot`과 카드 본문 `onDrop` 모두 `activeSlotRef.current`를 우선 사용하도록 정리한다. 드롭 처리 후에만 `finishDrag`를 호출한다.

- [ ] **Step 4: 실제 월간·주간 5개 Todo 순서 테스트 확장**

Playwright 테스트에서 `1,2,3,4,5`를 만들고 3번을 5번 앞 슬롯에 드롭한 뒤 정확히 `1,2,4,3,5`인지 확인한다. 같은 헬퍼를 월간 `.today-panel .today-item`과 주간 `.week-todo-column .today-item`에 각각 실행한다.

- [ ] **Step 5: 브라우저 회귀 테스트 통과 확인**

Run: `npx playwright test e2e/todo-drag-and-color.spec.ts --project=chromium --grep "same-height|rapid"`

Expected: PASS in both month and week views.

### Task 3: 전체 회귀 검증과 커밋

**Files:**
- Modify: none beyond Tasks 1–2
- Exclude from commit: `docs/superpowers/**`

**Interfaces:**
- Consumes: final source and tests from Tasks 1–2
- Produces: verified frontend change on a feature branch

- [ ] **Step 1: 프런트 전체 테스트 실행**

Run: `npm test -- --run`

Expected: all Vitest tests PASS with no new warnings.

- [ ] **Step 2: 프로덕션 빌드 실행**

Run: `npm run build`

Expected: TypeScript and Vite build PASS.

- [ ] **Step 3: 전체 Todo 드래그 브라우저 테스트 실행**

Run: `npx playwright test e2e/todo-drag-and-color.spec.ts --project=chromium`

Expected: all tests PASS.

- [ ] **Step 4: 변경 범위 확인**

Run: `git diff --check`

Expected: no whitespace errors. Only `DayTodoList.tsx`, `DayTodoList.test.tsx`, `app.css`, and the tracked Playwright spec are staged.

- [ ] **Step 5: 한국어 커밋 생성**

```bash
git add frontend/src/dashboard/DayTodoList.tsx \
  frontend/src/dashboard/DayTodoList.test.tsx \
  frontend/src/styles/app.css \
  frontend/e2e/todo-drag-and-color.spec.ts
git commit -m "fix(calendar): Todo 드래그 삽입 간격을 실시간으로 반영"
```

