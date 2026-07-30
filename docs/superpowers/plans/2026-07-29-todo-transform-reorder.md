# Todo Transform-only Reorder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Todo 재정렬에서 높이 재계산과 드롭 후 시각적 튐을 제거한다.

**Architecture:** 순수 계산 함수가 source·insertion·card height로 카드별 이동량과 최종 목적 인덱스를 만든다. `DayTodoList`는 카드 높이를 유지한 채 이 값을 CSS transform으로 적용하고, 절대 위치 오버레이 하나로 삽입 위치를 표시한다.

**Tech Stack:** React, TypeScript, CSS transforms, Vitest, Playwright

## Global Constraints

- 문서는 커밋하지 않는다.
- 기존 재정렬 API 형식은 변경하지 않는다.
- 월간과 주간이 공유하는 `DayTodoList`에서 동작한다.
- 드래그 중 `min-height`, 음수 `margin`, 카드 높이 축소를 사용하지 않는다.

---

### Task 1: Transform 미리보기 계산

**Files:**
- Create: `frontend/src/dashboard/todoTransformPreview.ts`
- Create: `frontend/src/dashboard/todoTransformPreview.test.ts`

**Interfaces:**
- Produces: `createTodoTransformPreview(count, sourceIndex, insertionIndex, distance)`

- [ ] 위·아래·원래 자리 이동의 실패 테스트를 작성한다.
- [ ] 테스트가 RED인지 확인한다.
- [ ] 목적 인덱스와 카드별 translate 값을 계산하는 최소 함수를 구현한다.
- [ ] 테스트가 GREEN인지 확인한다.

### Task 2: DayTodoList를 높이 불변 구조로 교체

**Files:**
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.test.tsx`
- Modify: `frontend/src/styles/app.css`
- Modify: `frontend/src/styles/app.test.ts`

**Interfaces:**
- Consumes: `createTodoTransformPreview`
- Produces: `data-preview-shift`, 단일 `.today-drop-indicator`

- [ ] 높이 불변·단일 오버레이 실패 테스트를 작성한다.
- [ ] 기존 interleaved DropSlot 렌더링을 제거한다.
- [ ] 카드별 translate와 절대 위치 indicator를 구현한다.
- [ ] 드래그 중에만 transform transition이 동작하도록 CSS를 변경한다.
- [ ] 컴포넌트와 CSS 테스트가 GREEN인지 확인한다.

### Task 3: 통합 검증과 병합

**Files:**
- Modify: `frontend/e2e/todo-drag-and-color.spec.ts`

- [ ] 월간·주간 좌표 연속성 브라우저 테스트를 작성한다.
- [ ] 전체 Vitest와 프로덕션 빌드를 실행한다.
- [ ] Chromium 테스트를 실행한다.
- [ ] 소스·테스트만 한국어 커밋하고 main에 병합한다.
