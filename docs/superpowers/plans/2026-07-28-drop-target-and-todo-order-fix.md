# Todo 드롭 대상과 생성 순서 수정 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 월간·주간에서 `여기에 놓기` 문구 위에 드롭해도 정렬이 저장되게 하고, 새 Todo가 모두 같은 순서값으로 생성되는 문제를 없앤다.

**Architecture:** `DayTodoList`의 전역 드롭 정리는 현재 브라우저 이벤트가 끝난 뒤 실행해 React의 로컬 `onDrop`이 먼저 처리되도록 한다. 안내 문구는 포인터 이벤트를 받지 않게 해 슬롯 자체가 안정적인 드롭 대상이 되게 한다. 서버는 사용자의 기존 개인 Todo 중 가장 큰 기본 순서 다음 값을 새 Todo에 부여한다.

**Tech Stack:** React 19, TypeScript 5.8, Vitest, Testing Library, Playwright, Spring Boot 3.5, Spring Data JPA, PostgreSQL

## Global Constraints

- 월간 선택 날짜 패널과 주간 날짜 칼럼은 동일한 동작을 해야 한다.
- 기존 사용자가 저장한 날짜별 순서는 변경하지 않는다.
- 진단 및 계획 문서는 커밋하지 않는다.
- 커밋 메시지는 한국어로 작성한다.

---

### Task 1: 안내 문구 중앙 드롭 보장

**Files:**
- Modify: `frontend/src/dashboard/DayTodoList.test.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/styles/app.css`
- Modify: `frontend/e2e/todo-drag-and-color.spec.ts`

**Interfaces:**
- Consumes: `onReorder(draggedKey: string, insertionIndex: number)`
- Produces: 슬롯 내부 어느 자식 위에 드롭해도 동일한 삽입 인덱스를 전달하는 `DropSlot`

- [ ] **Step 1: 실패하는 컴포넌트 회귀 테스트 작성**

드래그로 슬롯을 활성화한 뒤 `screen.getByText('여기에 놓기')`에 직접 `drop`하고 다음 호출을 검증한다.

```ts
expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:last', 1);
```

- [ ] **Step 2: 테스트가 현재 코드에서 실패하는지 확인**

Run: `npm test -- --run src/dashboard/DayTodoList.test.tsx`

Expected: 안내 `<span>`이 문서 캡처 단계에서 제거되어 `onReorder`가 호출되지 않음

- [ ] **Step 3: 최소 구현**

문서 `drop`/`dragend` 정리는 `queueMicrotask` 안에서 실행하고, `.today-drop-slot span`에는 `pointer-events: none`을 적용한다.

```ts
const clearDragState = () => {
  queueMicrotask(() => {
    setLocalDraggedKey(null);
    onDraggedItemChangeRef.current?.(null);
    setActiveInsertion(null);
  });
};
```

- [ ] **Step 4: 컴포넌트 테스트 통과 확인**

Run: `npm test -- --run src/dashboard/DayTodoList.test.tsx`

Expected: PASS

- [ ] **Step 5: 월간·주간 Chromium 회귀 테스트 추가**

Todo 5개를 생성하고 마지막 카드를 두 번째 카드 앞 슬롯 중앙에 놓은 뒤 월간과 주간 모두 첫째와 둘째 사이로 이동하는지 검증한다.

### Task 2: 신규 Todo 기본 순서 고유화

**Files:**
- Modify: `backend/src/main/java/com/serinder/todo/TodoRepository.java`
- Modify: `backend/src/main/java/com/serinder/todo/TodoService.java`
- Modify: `backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java`

**Interfaces:**
- Consumes: `TodoRepository.findNextDisplayOrder(UUID userId)`
- Produces: 사용자별로 증가하는 `PersonalTodo.displayOrder`

- [ ] **Step 1: 실패하는 API 통합 테스트 작성**

같은 사용자가 Todo 두 개를 생성했을 때 응답의 `displayOrder`가 각각 `0`, `1`이고 달력 조회 결과도 생성 순서인지 검증한다.

- [ ] **Step 2: 테스트가 현재 코드에서 실패하는지 확인**

Run: `mvn -Dtest=CalendarApiIntegrationTest#newTodosReceiveIncreasingDefaultDisplayOrders test`

Expected: 두 응답이 모두 `displayOrder=0`이라 실패

- [ ] **Step 3: 최소 구현**

저장소에서 사용자별 최대 `displayOrder + 1`을 조회해 `TodoService.create`의 생성자에 전달한다.

```java
@Query("select coalesce(max(todo.displayOrder), -1) + 1 from PersonalTodo todo where todo.userId = :userId")
int findNextDisplayOrder(@Param("userId") UUID userId);
```

- [ ] **Step 4: API 통합 테스트 통과 확인**

Run: `mvn -Dtest=CalendarApiIntegrationTest#newTodosReceiveIncreasingDefaultDisplayOrders test`

Expected: PASS

### Task 3: 전체 검증

**Files:**
- Verify: `frontend`
- Verify: `backend`

**Interfaces:**
- Consumes: Tasks 1–2 결과
- Produces: 월간·주간 실제 브라우저 및 전체 테스트 검증 증거

- [ ] **Step 1: 전체 프런트 테스트**

Run: `npm test -- --run`

Expected: 모든 Vitest 테스트 PASS

- [ ] **Step 2: 프런트 빌드**

Run: `npm run build`

Expected: TypeScript 및 Vite 빌드 PASS

- [ ] **Step 3: Chromium E2E**

Run: `npx playwright test e2e/todo-drag-and-color.spec.ts --project=chromium`

Expected: 월간·주간 Todo 5개 중앙 드롭 PASS

- [ ] **Step 4: 전체 백엔드 테스트**

Run: `mvn test`

Expected: 모든 Spring 테스트 PASS

- [ ] **Step 5: 코드와 테스트만 한국어 커밋**

```bash
git add frontend/src/dashboard/DayTodoList.tsx frontend/src/dashboard/DayTodoList.test.tsx \
  frontend/src/styles/app.css frontend/e2e/todo-drag-and-color.spec.ts \
  backend/src/main/java/com/serinder/todo/TodoRepository.java \
  backend/src/main/java/com/serinder/todo/TodoService.java \
  backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java
git commit -m "fix: Todo 드롭과 생성 순서를 안정화"
```
