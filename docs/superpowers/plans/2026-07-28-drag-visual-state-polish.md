# Drag Visual State Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Todo 드래그 종료 후 남는 반투명·배경·점선 상태를 제거하고, 색상/폴더 재정렬과 보관함·중요 표시 UI를 자연스럽게 다듬는다.

**Architecture:** 모든 드래그 종료 상태는 캡처 단계의 문서 이벤트에서 정리해 내부 `stopPropagation`과 무관하게 동작시킨다. 색상과 폴더 재정렬은 공용 FLIP 훅으로 실제 DOM 위치 차이를 애니메이션하고, 나머지 시각 변경은 기존 컴포넌트 구조와 CSS를 유지하며 최소 범위로 수정한다.

**Tech Stack:** React 19, TypeScript, Vitest, Testing Library, CSS, Web Animations API

## Global Constraints

- 기존 미추적 파일은 수정하거나 커밋하지 않는다.
- 계획 문서는 커밋하지 않는다.
- 커밋 메시지는 한국어로 작성한다.
- `prefers-reduced-motion` 환경에서는 재정렬 애니메이션을 생략한다.

---

### Task 1: 드래그 종료 상태의 일관된 정리

**Files:**
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/CalendarBoard.tsx`
- Modify: `frontend/src/dashboard/WeekBoard.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Test: `frontend/src/dashboard/DayTodoList.test.tsx`
- Test: `frontend/src/dashboard/CalendarDrag.test.tsx`

**Interfaces:**
- Consumes: 브라우저의 `dragend`, `drop` 이벤트와 기존 로컬 드래그 상태
- Produces: `stopPropagation` 여부와 무관하게 모든 드래그 시각 상태를 초기화하는 캡처 리스너

- [ ] **Step 1: 전파가 차단된 드롭 후에도 드래그 소스와 월간/주간 표시가 초기화되는 실패 테스트를 작성한다**

```tsx
fireEvent.dragStart(source, { dataTransfer });
fireEvent.drop(blockingDropTarget, { dataTransfer });
expect(source).toHaveAttribute('data-drag-source', 'false');
expect(day).toHaveAttribute('data-drop-hovered', 'false');
```

- [ ] **Step 2: 관련 테스트를 실행해 현재 구현에서 실패하는지 확인한다**

Run: `npm test -- --run src/dashboard/DayTodoList.test.tsx src/dashboard/CalendarDrag.test.tsx`
Expected: 드롭 전파 차단 뒤 상태가 남아 FAIL

- [ ] **Step 3: 문서 캡처 단계에서 전체 로컬 상태를 초기화한다**

```tsx
document.addEventListener('drop', clearDragState, true);
document.addEventListener('dragend', clearDragState, true);
```

- [ ] **Step 4: 관련 테스트가 통과하는지 확인한다**

Run: `npm test -- --run src/dashboard/DayTodoList.test.tsx src/dashboard/CalendarDrag.test.tsx`
Expected: PASS

### Task 2: 색상과 폴더 순서의 부드러운 이동

**Files:**
- Create: `frontend/src/hooks/useFlipReorder.ts`
- Modify: `frontend/src/todos/TodoColorPalette.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/styles/app.css`
- Test: `frontend/src/todos/TodoEditor.test.tsx`
- Test: `frontend/src/dashboard/TodoLibrary.test.tsx`

**Interfaces:**
- Produces: `useFlipReorder<T extends HTMLElement>(orderKey: string)` 훅과 컨테이너 ref
- Consumes: 자식의 `data-flip-key` 속성과 순서 키

- [ ] **Step 1: 실시간 순서 변경 시 `Element.animate`가 호출되는 실패 테스트를 작성한다**

```tsx
expect(element.animate).toHaveBeenCalledWith(
  expect.arrayContaining([expect.objectContaining({ transform: expect.any(String) })]),
  expect.objectContaining({ duration: 170 }),
);
```

- [ ] **Step 2: 색상 및 폴더 테스트를 실행해 실패를 확인한다**

Run: `npm test -- --run src/todos/TodoEditor.test.tsx src/dashboard/TodoLibrary.test.tsx`
Expected: 애니메이션 미구현으로 FAIL

- [ ] **Step 3: 이전/현재 위치 차이를 Web Animations API로 보간하는 공용 훅을 구현하고 두 목록에 연결한다**

```ts
node.animate(
  [{ transform: `translate(${dx}px, ${dy}px)` }, { transform: 'translate(0, 0)' }],
  { duration: 170, easing: 'cubic-bezier(.2,.8,.2,1)' },
);
```

- [ ] **Step 4: 편집 중 색상 원에 은은한 원형 점선과 이동 커서를 표시한다**

```css
.palette-edit-swatch { inset: -0.2rem; border: 1px dashed #777169; }
```

- [ ] **Step 5: 관련 테스트가 통과하는지 확인한다**

Run: `npm test -- --run src/todos/TodoEditor.test.tsx src/dashboard/TodoLibrary.test.tsx`
Expected: PASS

### Task 3: 보관함·상세·중요 표시 UI 정리

**Files:**
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/dashboard/ItemDetail.tsx`
- Modify: `frontend/src/styles/app.css`
- Test: `frontend/src/dashboard/TodoLibrary.test.tsx`
- Test: `frontend/src/dashboard/ItemDetail.test.tsx`
- Test: `frontend/src/dashboard/CalendarDrag.test.tsx`

**Interfaces:**
- Produces: 안내 문구가 포함된 최상위 드롭 영역, 카드 내부 중요 배지, 문구 없는 읽기 전용 상세 폼

- [ ] **Step 1: 빈 안내가 드롭 영역 내부에 있고 `수정 불가`가 없으며 중요 배지가 드래그 미리보기에 포함되는 테스트를 작성한다**

```tsx
expect(rootDropZone).toContainElement(screen.getByText('나중에 정할 Todo를 여기에 보관해 보세요.'));
expect(screen.queryByText('수정 불가')).not.toBeInTheDocument();
expect(preview.querySelector('.important-badge')).not.toBeNull();
```

- [ ] **Step 2: 관련 테스트를 실행해 실패를 확인한다**

Run: `npm test -- --run src/dashboard/TodoLibrary.test.tsx src/dashboard/ItemDetail.test.tsx src/dashboard/CalendarDrag.test.tsx`
Expected: 기존 분리 UI와 문구로 FAIL

- [ ] **Step 3: 안내 문구를 드롭 영역 내부로 옮기고 읽기 전용 문구를 제거한다**

```tsx
<div className="todo-library-root">
  {items.length === 0 && <p className="todo-library-empty">...</p>}
</div>
```

- [ ] **Step 4: 중요 배지를 카드 오른쪽 위 안쪽으로 옮겨 라이브 카드와 드래그 미리보기에서 잘리지 않게 한다**

```css
.important-badge { top: 0.22rem; right: 0.22rem; }
```

- [ ] **Step 5: 관련 테스트가 통과하는지 확인한다**

Run: `npm test -- --run src/dashboard/TodoLibrary.test.tsx src/dashboard/ItemDetail.test.tsx src/dashboard/CalendarDrag.test.tsx`
Expected: PASS

### Task 4: 전체 회귀 검증과 커밋

**Files:**
- Verify: `frontend/src`

**Interfaces:**
- Consumes: Tasks 1–3의 구현
- Produces: 전체 테스트와 빌드를 통과하는 커밋

- [ ] **Step 1: 프론트엔드 전체 테스트를 실행한다**

Run: `npm test -- --run`
Expected: PASS

- [ ] **Step 2: 프로덕션 빌드를 실행한다**

Run: `npm run build`
Expected: PASS

- [ ] **Step 3: 브라우저에서 월간·주간·보관함 드래그와 편집 UI를 확인한다**

Run: 로컬 개발 서버에서 월간/주간/보관함 드래그 시나리오 수행
Expected: 반투명·배경·점선 잔상이 없고 재정렬이 부드러우며 UI가 잘리지 않음

- [ ] **Step 4: 계획 문서와 기존 미추적 파일을 제외하고 한국어 메시지로 커밋한다**

```bash
git add frontend/src
git commit -m "fix: Todo 드래그 상태와 재정렬 UI 개선"
```
