# Todo Library Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 일정 생성·ICS 삭제·Todo 보관함 정렬과 카드 표현을 사용자 요구대로 일관되게 개선한다.

**Architecture:** 캘린더와 보관함 상태 변경 경로를 분리하고, 가져온 이벤트는 `DELETED` tombstone으로 영구 삭제 의미를 보존한다. 공통 제목 overflow 컴포넌트를 세 카드 표면에서 재사용하고 폴더 순서는 별도 reorder API로 저장한다.

**Tech Stack:** React 19, TypeScript, Vitest, Spring Boot 3.5, JPA, PostgreSQL, Flyway, JUnit 5

## Global Constraints

- 가져온 일정 삭제는 다음 ICS 동기화 후에도 유지한다.
- 카드 표면에는 제목만 표시하고 상세 데이터는 상세 화면에 남긴다.
- 사용자 소유권 격리를 모든 삭제·정렬 API에서 유지한다.
- 기존 사용자 미추적 파일은 수정하거나 커밋하지 않는다.

---

### Task 1: 일정 생성과 ICS 삭제

**Files:**
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/api/calendar.ts`
- Modify: `frontend/src/dashboard/ItemContextMenu.tsx`
- Modify: `backend/src/main/java/com/serinder/event/ImportedEvent.java`
- Modify: `backend/src/main/java/com/serinder/event/EventController.java`
- Modify: `backend/src/main/java/com/serinder/calendarimport/CalendarImportTransactionService.java`
- Create: `backend/src/main/resources/db/migration/V12__deleted_imported_events_and_folder_order.sql`
- Test: `frontend/src/dashboard/DashboardPage.test.tsx`
- Test: `frontend/src/dashboard/ItemContextMenu.test.tsx`
- Test: `backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java`
- Test: `backend/src/test/java/com/serinder/calendarimport/CalendarImportServiceTest.java`

**Interfaces:**
- Produces: `deleteImportedEvent(id: string): Promise<void>`
- Produces: `DELETE /api/events/{eventId}` which marks the owned event `DELETED`

- [ ] Add failing tests proving calendar-created Todo is absent from the library and imported events expose deletion.
- [ ] Add backend failing tests proving delete is user-scoped and deleted UIDs are not restored by reimport.
- [ ] Remove the unconditional library upsert from calendar Todo creation.
- [ ] Add `DELETED` source status, delete endpoint, frontend API call, and type-aware delete handling.
- [ ] Run focused frontend and backend tests until green.

### Task 2: 제목 전용 카드와 공통 overflow 이동

**Files:**
- Create: `frontend/src/dashboard/OverflowTitle.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/CalendarBoard.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/styles/app.css`
- Test: `frontend/src/dashboard/CalendarDrag.test.tsx`
- Test: `frontend/src/dashboard/TodoLibrary.test.tsx`

**Interfaces:**
- Produces: `OverflowTitle({ text, className? })`

- [ ] Update tests to require title-only cards and single-pass overflow on every surface; verify red.
- [ ] Extract the measured overflow implementation into `OverflowTitle`.
- [ ] Remove compact course/type/time/deadline labels and render the shared title component.
- [ ] Run focused card tests until green.

### Task 3: Persisted folder drag ordering

**Files:**
- Modify: `backend/src/main/java/com/serinder/todo/TodoFolder.java`
- Modify: `backend/src/main/java/com/serinder/todo/TodoFolderRepository.java`
- Modify: `backend/src/main/java/com/serinder/todo/TodoFolderService.java`
- Modify: `backend/src/main/java/com/serinder/todo/TodoFolderController.java`
- Modify: `frontend/src/api/calendar.ts`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/dashboard/Sidebar.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Test: `backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java`
- Test: `frontend/src/dashboard/TodoLibrary.test.tsx`
- Test: `frontend/src/dashboard/DashboardPage.test.tsx`

**Interfaces:**
- Produces: `TodoFolder.displayOrder`
- Produces: `reorderTodoFolders(folderIds: string[]): Promise<void>`
- Produces: `POST /api/todo-folders/reorder`

- [ ] Add failing API and component tests for folder ordering and ownership.
- [ ] Add Flyway column/backfill, entity field, ordered repository query, and transactional reorder.
- [ ] Add folder drag MIME type and insertion slots, then optimistically persist the ordered IDs.
- [ ] Run focused folder tests until green.

### Task 4: 보관함 폼과 레이아웃 마감

**Files:**
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/dashboard/Sidebar.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/todos/TodoEditor.tsx`
- Modify: `frontend/src/styles/app.css`
- Test: `frontend/src/dashboard/TodoLibrary.test.tsx`
- Test: `frontend/src/dashboard/DashboardPage.test.tsx`
- Test: `frontend/src/todos/TodoEditor.test.tsx`
- Test: `frontend/src/styles/app.test.ts`

**Interfaces:**
- Consumes: `interactionResetKey: string`

- [ ] Add failing tests for copy, empty-state removal, outside-click/view-switch dismissal, and sidebar widths.
- [ ] Apply final copy, separators, fixed icon sizing, quiet cancel styling, and `15rem` weekly width.
- [ ] Run all focused tests until green.

### Task 5: Integration verification and delivery

**Files:**
- Verify all changed files

- [ ] Run `npm test -- --run` in `frontend`.
- [ ] Run `npm run build` in `frontend`.
- [ ] Run `./mvnw test` or `mvn test` in `backend`.
- [ ] Run browser QA for create, delete, marquee, folder reorder, and form dismissal.
- [ ] Review `git diff --check` and changed-file scope.
- [ ] Commit the feature branch, fast-forward merge to `main`, verify again, and clean the worktree.
