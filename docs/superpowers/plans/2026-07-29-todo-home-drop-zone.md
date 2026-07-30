# Todo Home Drop Zone Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Todo 원본 자리의 중복 드롭 영역과 드래그 시작 시 위치 튐을 제거한다.

**Architecture:** `DayTodoList`가 원본 앞·뒤 인덱스를 하나의 home insertion으로 정규화한다. 원본 앞 슬롯은 드래그 중 CSS로 제거하고, dragstart와 동시에 home insertion을 활성화한다.

**Tech Stack:** React, TypeScript, Vitest, Testing Library, CSS

## Global Constraints

- 문서 파일은 커밋하지 않는다.
- 기존 Todo 재정렬 API와 저장 인덱스 규칙은 변경하지 않는다.
- 월간과 주간이 공유하는 `DayTodoList`에서 한 번만 수정한다.

---

### Task 1: 원래 자리 슬롯 통합

**Files:**
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.test.tsx`
- Modify: `frontend/src/styles/app.css`
- Modify: `frontend/src/styles/app.test.ts`

**Interfaces:**
- Consumes: `calendarItemKey(item)`, `activeSlotRef`, `DropSlot`
- Produces: 정규화된 home insertion과 `data-suppressed` 슬롯 상태

- [ ] **Step 1: 실패하는 컴포넌트 테스트 작성**

드래그 시작 직후 원본 뒤 슬롯만 활성화되고 원본 앞 슬롯은
`data-suppressed="true"`인지 검증한다. 원본 카드 위·아래 dragOver도 같은 슬롯을 유지해야 한다.

- [ ] **Step 2: RED 확인**

Run: `npm test -- --run src/dashboard/DayTodoList.test.tsx`

- [ ] **Step 3: 최소 구현**

드래그 인덱스를 계산하고 두 home 인덱스를 원본 뒤 인덱스로 정규화한다.
dragstart에서 home 슬롯을 즉시 활성화하고 원본 앞 슬롯에 suppressed 상태를 전달한다.

- [ ] **Step 4: 실패하는 CSS 테스트 작성 및 RED 확인**

Suppressed 슬롯의 `min-height`, `opacity`, `pointer-events`가 제거되는지 검증한다.

- [ ] **Step 5: 최소 CSS 구현**

`.today-drop-slot[data-suppressed='true']`의 높이·여백·테두리·포인터 영역을 제거한다.

- [ ] **Step 6: 전체 검증**

Run: `npm test -- --run`
Run: `npm run build`
Run: 월간·주간 Playwright 드래그 테스트

- [ ] **Step 7: 한국어 커밋 및 main 병합**

소스와 테스트 파일만 커밋하고 이 계획 및 설계 문서는 제외한다.
