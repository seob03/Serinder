# Stable Live Reorder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 빠른 왕복 드래그에서도 색상과 폴더 재정렬 애니메이션이 중첩되거나 진동하지 않게 한다.

**Architecture:** 공용 FLIP 훅이 현재 보이는 좌표에서 최종 레이아웃으로 애니메이션을 재타기팅하고 기존 애니메이션을 취소한다. 각 목록은 계산된 순서가 실제로 달라질 때만 상태를 갱신하며, 폴더의 별도 margin 삽입 효과를 제거한다.

**Tech Stack:** React 19, TypeScript, Web Animations API, Vitest, Testing Library

## Global Constraints

- 문서는 커밋하지 않는다.
- 기존 미추적 파일은 수정하지 않는다.
- 커밋 메시지는 한국어로 작성한다.
- `prefers-reduced-motion`을 존중한다.

---

### Task 1: FLIP 애니메이션 재타기팅

**Files:**
- Modify: `frontend/src/dashboard/useFlipReorder.ts`
- Test: `frontend/src/dashboard/useFlipReorder.test.tsx`

**Interfaces:**
- Consumes: `data-flip-key` 자식과 `orderKey`
- Produces: 요소별 단일 활성 위치 애니메이션

- [ ] **Step 1: 연속 재정렬 시 기존 애니메이션을 취소하는 실패 테스트를 작성한다**

```tsx
rerender(<ReorderHarness keys={['second', 'first']} />);
rerender(<ReorderHarness keys={['first', 'second']} />);
expect(firstAnimation.cancel).toHaveBeenCalledOnce();
```

- [ ] **Step 2: 테스트를 실행해 기존 애니메이션이 취소되지 않아 실패하는지 확인한다**

Run: `npm test -- --run src/dashboard/useFlipReorder.test.tsx`
Expected: 기존 구현은 `cancel`을 호출하지 않아 FAIL

- [ ] **Step 3: 현재 화면 위치를 측정하고 이전 애니메이션을 취소한 뒤 새 최종 위치로 연결한다**

```ts
const visual = element.getBoundingClientRect();
activeAnimations.current.get(key)?.cancel();
const layout = element.getBoundingClientRect();
element.animate([
  { transform: `translate(${visual.left - layout.left}px, ${visual.top - layout.top}px)` },
  { transform: 'translate(0, 0)' },
], options);
```

- [ ] **Step 4: 훅 테스트를 실행해 통과를 확인한다**

Run: `npm test -- --run src/dashboard/useFlipReorder.test.tsx`
Expected: PASS

### Task 2: 중복 재정렬과 폴더 레이아웃 진동 제거

**Files:**
- Modify: `frontend/src/todos/TodoColorPalette.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/styles/app.css`
- Test: `frontend/src/todos/TodoEditor.test.tsx`
- Test: `frontend/src/dashboard/TodoLibrary.test.tsx`

**Interfaces:**
- Produces: 동일 순서를 재렌더하지 않는 색상/폴더 미리보기

- [ ] **Step 1: 같은 삽입 결과를 반복 계산해도 순서 변경이 한 번만 일어나는 실패 테스트를 작성한다**

```tsx
fireEvent.dragOver(target, dragEvent);
fireEvent.dragOver(target, dragEvent);
expect(screenOrder()).toEqual(expectedOrder);
```

- [ ] **Step 2: 관련 테스트를 실행해 불필요한 상태 갱신을 재현한다**

Run: `npm test -- --run src/todos/TodoEditor.test.tsx src/dashboard/TodoLibrary.test.tsx`
Expected: 새 동일 배열을 반환하는 기존 구현으로 FAIL

- [ ] **Step 3: 계산 결과가 현재 ID 순서와 같으면 기존 상태 객체를 반환한다**

```ts
return next.every((entry, index) => entry.id === current[index]?.id) ? current : next;
```

- [ ] **Step 4: 폴더의 순서 이동과 중복되는 margin 기반 삽입 애니메이션을 제거한다**

```css
.todo-folder[data-gap-open='true'] { /* border/background only */ }
```

- [ ] **Step 5: 관련 테스트가 통과하는지 확인한다**

Run: `npm test -- --run src/todos/TodoEditor.test.tsx src/dashboard/TodoLibrary.test.tsx`
Expected: PASS

### Task 3: 회귀 검증과 병합

**Files:**
- Verify: `frontend/src`

**Interfaces:**
- Produces: 검증된 한국어 커밋과 `main` 병합

- [ ] **Step 1: 전체 테스트를 실행한다**

Run: `npm test -- --run`
Expected: PASS

- [ ] **Step 2: 프로덕션 빌드를 실행한다**

Run: `npm run build`
Expected: PASS

- [ ] **Step 3: 코드와 테스트만 한국어 메시지로 커밋하고 `main`에 병합한다**

```bash
git commit -m "fix(calendar): 색상과 폴더 재정렬 흔들림 방지"
```
