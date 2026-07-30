# Todo Full-Card Drop Target Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Todo 카드 전체를 위·아래 삽입 판정 영역으로 사용하고, 카드 한 장 크기의 드롭 공간 어디에 놓아도 정확한 순서를 저장한다.

**Architecture:** `DayTodoList`와 `TodoLibrary`가 드래그 중 최신 삽입 인덱스를 React 상태와 동기 참조값에 함께 기록한다. 상태는 큰 삽입 공간을 렌더링하고, 동기 참조값은 `dragover` 직후 발생한 `drop`에서도 최신 인덱스를 보장한다.

**Tech Stack:** React 19, TypeScript 5.8, Vitest, Testing Library, CSS, Playwright

## Global Constraints

- 대상 카드 위쪽 절반은 카드 앞, 아래쪽 절반은 카드 뒤로 판정한다.
- 열린 삽입 공간 전체에서 동일한 위치로 드롭할 수 있어야 한다.
- 선택 날짜 목록, 주간 일정, Todo 보관함에 같은 규칙을 적용한다.
- 설계 및 계획 문서는 커밋하지 않는다.

---

### Task 1: 날짜별 Todo 카드의 최신 삽입 인덱스 보장

**Files:**
- Modify: `frontend/src/dashboard/DayTodoList.test.tsx`
- Modify: `frontend/src/dashboard/CalendarDrag.test.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`

**Interfaces:**
- Consumes: `onReorder(draggedKey: string, insertionIndex: number)`
- Produces: 카드 전체 위·아래 절반에서 동기적으로 갱신되는 삽입 인덱스

- [ ] **Step 1: 빠른 카드 드롭 회귀 테스트 작성**

`dragOver`에서 아래쪽 절반을 가리킨 직후 React 재렌더링을 기다리지 않고 `drop`을 발생시킨다. `onReorder`가 대상 카드 뒤 슬롯 인덱스를 받는지 검증한다.

- [ ] **Step 2: 회귀 테스트가 현재 코드에서 실패하는지 확인**

Run: `npm test -- --run src/dashboard/DayTodoList.test.tsx src/dashboard/CalendarDrag.test.tsx`

Expected: 빠른 아래쪽 드롭이 이전 상태 또는 카드 앞 인덱스를 전달해 실패

- [ ] **Step 3: 동기 삽입 인덱스 참조 구현**

`DayTodoList`에 `activeSlotRef`를 추가한다. 카드 `dragover`에서 상태와 참조값을 같은 인덱스로 갱신하고, 카드 및 슬롯 `drop`에서 참조값을 우선 사용한다. 모든 드래그 종료 경로에서 상태와 참조값을 함께 초기화한다.

- [ ] **Step 4: 날짜별 드래그 테스트 통과 확인**

Run: `npm test -- --run src/dashboard/DayTodoList.test.tsx src/dashboard/CalendarDrag.test.tsx`

Expected: PASS

### Task 2: Todo 보관함 카드 전체 판정 적용

**Files:**
- Modify: `frontend/src/dashboard/TodoLibrary.test.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`

**Interfaces:**
- Consumes: `onMove(itemKey: string, folderId: string | null, displayOrder: number)`
- Produces: 보관함 카드 위·아래 절반에서 계산된 최종 삽입 인덱스

- [ ] **Step 1: 보관함 카드 전체 드롭 테스트 작성**

루트 및 폴더 내부 카드의 위·아래 절반에 드래그한 뒤 카드 본체에 바로 놓는다. 열린 안내 문구를 직접 선택하지 않아도 최종 `onMove` 순서가 맞는지 검증한다.

- [ ] **Step 2: 회귀 테스트가 현재 코드에서 실패하는지 확인**

Run: `npm test -- --run src/dashboard/TodoLibrary.test.tsx`

Expected: 카드 본체에 드롭하면 부모 보관함 끝으로 이동하거나 이전 슬롯을 사용해 실패

- [ ] **Step 3: 보관함 삽입 인덱스 상태와 참조 구현**

`TodoCards`가 카드 경계와 포인터 Y 좌표로 앞·뒤 인덱스를 계산한다. 활성 간격 키와 최종 인덱스를 동기 참조값에 기록하고 카드 본체 `drop`에서 `dropAt`을 호출한다. 드롭과 드래그 종료 시 두 값을 모두 초기화한다.

- [ ] **Step 4: 보관함 테스트 통과 확인**

Run: `npm test -- --run src/dashboard/TodoLibrary.test.tsx`

Expected: PASS

### Task 3: 카드 크기의 활성 삽입 공간

**Files:**
- Modify: `frontend/src/styles/app.test.ts`
- Modify: `frontend/src/styles/app.css`

**Interfaces:**
- Consumes: `[data-gap-open='true']`
- Produces: `today-drop-slot`과 `library-drop-slot`의 카드 크기 시각 피드백

- [ ] **Step 1: 활성 슬롯 높이 회귀 테스트 작성**

활성 날짜 슬롯과 보관함 슬롯의 계산된 `min-height`가 각각 인접 Todo 카드의 실사용 높이에 가까운 `4rem` 이상인지 검증한다.

- [ ] **Step 2: 현재 CSS에서 실패 확인**

Run: `npm test -- --run src/styles/app.test.ts`

Expected: 현재 `2.35rem`, `1.65rem` 높이로 실패

- [ ] **Step 3: 활성 슬롯을 카드 크기로 확장**

날짜 슬롯과 보관함 슬롯의 활성 `min-height`를 `4.25rem`로 통일한다. 안내 텍스트는 중앙 정렬하고, 점선과 옅은 배경은 유지한다. 비활성 슬롯은 기존 간격을 유지한다.

- [ ] **Step 4: CSS 테스트 통과 확인**

Run: `npm test -- --run src/styles/app.test.ts`

Expected: PASS

### Task 4: 전체 검증과 병합

**Files:**
- Verify only: `frontend`

**Interfaces:**
- Consumes: Tasks 1–3의 완성된 동작
- Produces: 검증된 한국어 커밋과 `main` 병합

- [ ] **Step 1: 전체 프런트 테스트 실행**

Run: `npm test -- --run`

Expected: 모든 테스트 PASS

- [ ] **Step 2: 프로덕션 빌드 실행**

Run: `npm run build`

Expected: TypeScript 및 Vite 빌드 PASS

- [ ] **Step 3: 실제 Chromium 드래그 검증**

Run: `npx playwright test "e2e/todo-drag-and-color.spec.ts" --project=chromium`

Expected: Todo 네이티브 드래그 E2E PASS

- [ ] **Step 4: 코드 파일과 테스트만 한국어 커밋**

Commit: `fix(calendar): Todo 카드 전체 드롭 영역을 확대`

- [ ] **Step 5: 작업 브랜치를 main에 병합**

Merge commit: `merge: Todo 카드 전체 드롭 영역 개선 반영`

