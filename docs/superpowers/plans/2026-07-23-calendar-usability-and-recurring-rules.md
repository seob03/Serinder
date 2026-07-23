# Calendar Usability and Recurring Rules Implementation Plan

> **For Codex:** Execute this plan task-by-task with test-driven development. Keep imported ICS deletion out of scope.

**Goal:** Polish Serinder's desktop calendar UI, preserve original schedule dates across moves, and make weekly recurrence and personal-Todo deletion rules reliable.

**Architecture:** Extend the backend calendar representation with an immutable source start while retaining the existing effective placement start. Normalize recurring schedules to a selected weekday and fixed weekly cadence, and persist per-occurrence exclusions so deleted instances cannot return. Keep page-level transient UI state in `DashboardPage`, share drag state across calendar surfaces, and reuse small SVG/button/context-menu primitives.

**Tech Stack:** Java 21, Spring Boot 3.5, JPA, Flyway, PostgreSQL/Testcontainers, React 19, TypeScript, Vite, Vitest, Testing Library.

---

## Task 1: Preserve Original Start Dates

**Files:**

- Modify: `backend/src/main/java/com/serinder/calendar/CalendarItemResponse.java`
- Modify: `backend/src/main/java/com/serinder/calendar/CalendarItemService.java`
- Modify: `backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java`
- Modify: `frontend/src/api/calendar.ts`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/ItemDetail.tsx`
- Test: `frontend/src/dashboard/CalendarDrag.test.tsx`
- Test: `frontend/src/dashboard/ItemDetail.test.tsx`

1. Add a failing backend integration assertion that a moved item returns the effective date in `startsAt` and its unchanged source date in `originalStartsAt`.
2. Add `originalStartsAt` to `CalendarItemResponse` and populate it before applying placement overrides.
3. Run the focused backend test and confirm it passes.
4. Add failing frontend tests showing original metadata after an optimistic move and in details.
5. Extend `CalendarItem`; render metadata from `originalStartsAt ?? startsAt`; keep placement and range calculations on `startsAt`.
6. Run focused frontend tests and commit.

## Task 2: Normalize Weekly Recurrence and Persist Exclusions

**Files:**

- Create: `backend/src/main/resources/db/migration/V9__weekly_recurrence_and_exclusions.sql`
- Create: `backend/src/main/java/com/serinder/recurrence/RecurringScheduleExclusion.java`
- Create: `backend/src/main/java/com/serinder/recurrence/RecurringScheduleExclusionRepository.java`
- Modify: `backend/src/main/java/com/serinder/recurrence/RecurringSchedule.java`
- Modify: `backend/src/main/java/com/serinder/recurrence/RecurringScheduleController.java`
- Modify: `backend/src/main/java/com/serinder/recurrence/RecurringScheduleService.java`
- Modify: `backend/src/main/java/com/serinder/todo/TodoService.java`
- Modify: `backend/src/test/java/com/serinder/recurrence/RecurringScheduleIntegrationTest.java`

1. Add failing integration tests for first selected weekday on/after registration start, inclusive weekly generation, same-day and 1–30-day deadlines, and validation failures.
2. Add V9 columns for registration bounds and weekday, migrate existing schedules to weekly/day semantics, extend the deadline constraint, and create the exclusion table keyed by schedule and occurrence number.
3. Change recurrence request/response and generation logic to weekly weekday rules and three deadline modes.
4. Run focused recurrence tests.
5. Add failing tests proving individual deletion creates an exclusion that survives schedule edits and whole-series deletion removes moved/completed/edited/library occurrences.
6. Record exclusions when a linked personal Todo is deleted; skip exclusions during regeneration; make whole-series deletion remove every linked placement and Todo before deleting the schedule.
7. Run focused recurrence tests and commit.

## Task 3: Update the Recurring Schedule UI

**Files:**

- Modify: `frontend/src/api/calendar.ts`
- Modify: `frontend/src/dashboard/RecurringSchedules.tsx`
- Modify: `frontend/src/dashboard/RecurringSchedules.test.tsx`
- Modify: `frontend/src/styles/app.css`

1. Replace existing tests with failing expectations for “언제부터 등록할까요?”, “언제까지 등록할까요?”, weekday selection, fixed weekly copy, and same-day/N-day/fixed-date deadlines.
2. Update API types and form state. Remove interval and relative-week inputs; constrain day count to 1–30.
3. Apply shared modal/button styling and matching cancel/save geometry.
4. Run the recurring UI test and commit.

## Task 4: Add Personal-Todo Context Menu Deletion

**Files:**

- Create: `frontend/src/dashboard/ItemContextMenu.tsx`
- Create: `frontend/src/dashboard/ItemContextMenu.test.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/CalendarBoard.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/styles/app.css`
- Test: `frontend/src/dashboard/DashboardPage.test.tsx`
- Test: `frontend/src/dashboard/CalendarDrag.test.tsx`

1. Add failing component tests for right-click placement, Escape/outside closure, confirmation, and imported-event exclusion.
2. Implement the small accessible context menu and common deletion confirmation.
3. Wire it to monthly chips, daily/weekly cards, and library cards only for `PERSONAL_TODO`.
4. Restore prior items and show a concise alert if deletion fails.
5. Run focused tests and commit.

## Task 5: Make Drag State Shared and Reliable

**Files:**

- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/CalendarBoard.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/dashboard/CalendarDrag.test.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.test.tsx`
- Modify: `frontend/src/styles/app.css`

1. Add a failing cross-column drag test showing state clears after the source node moves/unmounts.
2. Lift the dragged item key to `DashboardPage`; clear it on drop, drag end, item collection changes, and view switches.
3. Remove card opacity styling while retaining precise insertion markers.
4. Verify month-to-day, week-to-week, and library-to-week drops with focused tests.
5. Commit.

## Task 6: Polish Sidebar, Icons, and Profile Footer

**Files:**

- Create: `frontend/src/dashboard/Icons.tsx`
- Modify: `frontend/src/dashboard/Sidebar.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/dashboard/ProfileMenu.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/CalendarBoard.tsx`
- Modify: `frontend/src/dashboard/Sidebar.test.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.test.tsx`
- Modify: `frontend/src/dashboard/ProfileMenu.test.tsx`
- Modify: `frontend/src/styles/app.css`

1. Add failing tests for SVG actions, native full-name tooltips, compact counts, footer ordering, upward profile menu, and month/week visibility.
2. Increase the sidebar to 17rem, tighten type/spacing, and add ellipsis/title behavior.
3. Replace emoji/text glyphs with reusable SVG components.
4. Move profile/logout from the calendar toolbar into the sidebar sticky footer beneath ICS integration.
5. Replace the open-sidebar circular close control with a centered bare chevron.
6. Run focused tests and commit.

## Task 7: Polish Calendar Views, Details, Deadlines, and Buttons

**Files:**

- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/WeekBoard.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/ItemDetail.tsx`
- Modify: `frontend/src/dashboard/deadline.ts`
- Modify: `frontend/src/dashboard/deadline.test.ts`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/dashboard/ItemDetail.test.tsx`
- Modify: `frontend/src/styles/app.css`

1. Add failing tests for view-switch cleanup, instant week navigation, new weekly header structure, compact empty copy, original start/deadline detail, and the separate `(오늘 기준)` label.
2. Remove week transition direction state, animation classes, and artificial delays.
3. Clear details, editors, dialogs, and context menus on view changes.
4. Restyle weekly headers and reduce monthly top spacing to fit a desktop viewport.
5. Remove the placement-date field from details and add original start, deadline, and status rows.
6. Introduce shared quiet/icon/danger button styles and apply them to all touched dialogs.
7. Run focused tests and commit.

## Task 8: Full Verification, Browser QA, and Main Merge

**Files:**

- Verify all changed files.

1. Run `./mvnw test` in `backend`.
2. Run `npm test -- --run` and `npm run build` in `frontend`.
3. Start the backend and frontend development servers.
4. Perform desktop browser QA for month/week switching, sidebar open/closed states, profile menu, drag/drop, recurring forms, context menus, details, and ICS non-deletion.
5. Fix any observed defect with a failing regression test first, then repeat the focused and full checks.
6. Review the final diff for scope, security, accessibility, and accidental changes.
7. Commit remaining verified fixes.
8. Merge `codex/calendar-usability-polish` into `main`, rerun the full test/build gate on merged `main`, and remove the finished worktree without touching pre-existing untracked files.
