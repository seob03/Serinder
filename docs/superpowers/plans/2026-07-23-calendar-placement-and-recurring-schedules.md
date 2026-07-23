# Calendar Placement and Recurring Schedules Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 일정 원본과 사용자 배치를 분리해 캘린더와 임시 보관함 사이의 양방향 이동, 시작일 단일 표시, 마감 D-day, 반복 강의, 개선된 데스크톱 UI를 제공한다.

**Architecture:** Spring Boot에는 일정 유형과 무관한 `CalendarItemPlacement`를 추가하고, 캘린더 조회와 보관함 조회가 이 배치를 기준으로 동작하게 한다. React에서는 `DashboardPage`의 서버 조정 책임을 작은 프로필·보관함·반복 일정 컴포넌트와 순수 일정 계산 함수로 나누며, HTML Drag and Drop의 payload는 기존 `TYPE:id` 키를 유지한다.

**Tech Stack:** Java 21, Spring Boot 3.5, Spring Data JPA, Flyway, PostgreSQL/H2, React 19, TypeScript, Vite, Vitest, Testing Library

## Global Constraints

- 모든 날짜 계산은 `Asia/Seoul` 기준이다.
- 모든 일정은 시작 날짜에만 한 번 표시하고 마감일은 이동 시 유지한다.
- 배치 날짜가 없으면 임시 Todo 보관함에만 표시한다.
- ICS 갱신은 사용자 배치·폴더·순서·완료 상태를 덮어쓰지 않는다.
- 폴더 계층은 한 단계이며 최상위 Todo를 위한 `미분류` 제목을 만들지 않는다.
- 월간과 주간의 사이드바 상태를 따로 기억하고 주간 기본값은 접힘이다.
- 주간 화면에서는 오늘 할 일과 프로필 메뉴를 표시하지 않는다.
- 현재 작업 트리의 미추적 `V6__recurring_todos.sql`, `RecurringTodoEditor.tsx`, 인증 통합 테스트, 기존 계획 문서는 삭제하지 않는다.

---

## File Structure

- `backend/src/main/java/com/serinder/calendar/CalendarItemPlacement.java`: 공통 배치 엔티티
- `backend/src/main/java/com/serinder/calendar/CalendarItemPlacementRepository.java`: 사용자·항목별 배치 조회
- `backend/src/main/java/com/serinder/calendar/CalendarItemPlacementService.java`: 날짜·보관함·폴더·순서 이동
- `backend/src/main/java/com/serinder/calendar/CalendarItemService.java`: 시작일 단일 캘린더 조회
- `backend/src/main/java/com/serinder/recurrence/RecurringSchedule*.java`: 반복 규칙과 미래 회차 재생성
- `frontend/src/dashboard/ProfileMenu.tsx`: 월간 전용 내정보 메뉴
- `frontend/src/dashboard/TodoLibrary.tsx`: 최상위·폴더 보관함과 전체 카드 드래그
- `frontend/src/dashboard/deadline.ts`: 마감 D-day 순수 계산
- `frontend/src/todos/RecurringTodoEditor.tsx`: 확정된 반복 규칙 편집기
- `frontend/src/dashboard/DashboardPage.tsx`: API 호출과 화면 상태 조정

### Task 1: Desktop Shell, Date Fields, Profile Menu

**Files:**
- Create: `frontend/src/dashboard/ProfileMenu.tsx`
- Create: `frontend/src/dashboard/ProfileMenu.test.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/todos/TodoEditor.tsx`
- Modify: `frontend/src/styles/app.css`
- Modify: `frontend/src/styles/app.test.ts`

**Interfaces:**
- Produces: `ProfileMenu({ email, onLogout }: { email: string; onLogout(): Promise<void> | void })`
- Produces: 월간·주간별 `leftPanelOpen` 상태와 책갈피형 `PanelToggle`

- [ ] **Step 1: Write failing profile, sidebar, and date-layout tests**

```tsx
expect(screen.getByRole('button', { name: '내정보 열기' })).toHaveTextContent('S');
fireEvent.click(screen.getByRole('button', { name: '내정보 열기' }));
fireEvent.click(screen.getByRole('button', { name: '로그아웃' }));
expect(onLogout).toHaveBeenCalledOnce();

fireEvent.click(screen.getByRole('button', { name: '주간 확대' }));
expect(screen.queryByRole('button', { name: '내정보 열기' })).not.toBeInTheDocument();
expect(screen.getByRole('button', { name: '왼쪽 패널 열기' })).toHaveClass('panel-bookmark');
```

CSS 테스트는 `.weekly-item-dialog .todo-date-grid`가 좁은 폭에서 `grid-template-columns: 1fr`이 되는지 검증한다.

- [ ] **Step 2: Run tests and verify RED**

Run: `cd frontend && npm run test:run -- src/dashboard/ProfileMenu.test.tsx src/dashboard/DashboardPage.test.tsx src/styles/app.test.ts`

Expected: `ProfileMenu` 미존재, 주간 패널 버튼 미존재, 날짜 그리드 규칙 불일치로 실패.

- [ ] **Step 3: Implement the shell behavior**

```tsx
export function ProfileMenu({ email, onLogout }: ProfileMenuProps) {
  const [open, setOpen] = useState(false);
  const initial = email.trim().charAt(0).toUpperCase() || '?';
  return <div className="profile-menu">
    <button type="button" className="profile-avatar" aria-label="내정보 열기"
      aria-expanded={open} onClick={() => setOpen((value) => !value)}>{initial}</button>
    {open && <div role="menu" aria-label="내정보">
      <span>{email}</span>
      <button role="menuitem" type="button" onClick={() => void onLogout()}>로그아웃</button>
    </div>}
  </div>;
}
```

`App`의 고정 `session-bar`를 제거하고 인증된 화면에 `email`과 `logout`을 `DashboardPage`로 전달한다. 월간에서만 `ProfileMenu`를 렌더링한다. 주간에도 `.dashboard-left`를 렌더링하되 닫히면 폭을 0으로 만들고 `.panel-bookmark`만 viewport 왼쪽에 고정한다.

- [ ] **Step 4: Add Escape/outside-click/focus restoration**

`ProfileMenu`는 opener ref와 menu ref를 사용한다. document `pointerdown`과 `keydown` listener를 effect에서 등록·해제하고, 닫을 때 opener에 포커스를 돌린다.

- [ ] **Step 5: Run tests and commit**

Run: `cd frontend && npm run test:run -- src/dashboard/ProfileMenu.test.tsx src/dashboard/DashboardPage.test.tsx src/styles/app.test.ts`

Expected: PASS.

Commit: `git commit -m "feat: polish dashboard shell and profile menu"`

### Task 2: Common Placement Persistence and API

**Files:**
- Create: `backend/src/main/resources/db/migration/V7__calendar_item_placements.sql`
- Create: `backend/src/main/java/com/serinder/calendar/CalendarItemPlacement.java`
- Create: `backend/src/main/java/com/serinder/calendar/CalendarItemPlacementRepository.java`
- Create: `backend/src/main/java/com/serinder/calendar/CalendarItemPlacementService.java`
- Modify: `backend/src/main/java/com/serinder/calendar/CalendarItemController.java`
- Modify: `backend/src/main/java/com/serinder/calendar/CalendarItemResponse.java`
- Modify: `backend/src/main/java/com/serinder/calendar/CalendarItemService.java`
- Modify: `backend/src/main/java/com/serinder/todo/PersonalTodo.java`
- Modify: `backend/src/main/java/com/serinder/todo/TodoService.java`
- Test: `backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java`

**Interfaces:**
- Produces: `PATCH /api/calendar-items/{type}/{id}/placement`
- Produces: `PlacementRequest(LocalDate scheduledDate, UUID folderId, Integer displayOrder)`
- Produces: `GET /api/calendar-items/library`
- Produces: response fields `scheduledDate`, `deadlineAt`, `inLibrary`, `userModified`

- [ ] **Step 1: Write failing placement integration tests**

```java
mockMvc.perform(patch("/api/calendar-items/IMPORTED_EVENT/{id}/placement", eventId)
        .contentType(APPLICATION_JSON)
        .content("{\"scheduledDate\":null,\"folderId\":\"" + folderId + "\",\"displayOrder\":0}"))
    .andExpect(status().isOk())
    .andExpect(jsonPath("$.inLibrary").value(true))
    .andExpect(jsonPath("$.scheduledDate").doesNotExist());
```

같은 테스트에서 캘린더 조회에서 사라지고 library 조회에 나타나는지, 다른 사용자가 이동할 수 없는지, 다시 날짜에 배치할 때 마감이 유지되는지 검증한다.

- [ ] **Step 2: Run backend test and verify RED**

Run: `cd backend && ./mvnw -Dtest=CalendarApiIntegrationTest test`

Expected: placement endpoint와 테이블이 없어 실패.

- [ ] **Step 3: Add migration and entity**

```sql
CREATE TABLE calendar_item_placements (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  item_type VARCHAR(32) NOT NULL,
  item_id UUID NOT NULL,
  scheduled_date DATE,
  folder_id UUID REFERENCES todo_folders(id) ON DELETE SET NULL,
  display_order INTEGER NOT NULL DEFAULT 0,
  user_modified BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMP WITH TIME ZONE NOT NULL,
  updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
  CONSTRAINT uq_calendar_item_placement UNIQUE (user_id, item_type, item_id),
  CONSTRAINT ck_library_folder CHECK (scheduled_date IS NULL OR folder_id IS NULL)
);
```

`PersonalTodo.dueAt`은 library 생성 지원을 위해 nullable로 바꾸고 기존 Todo에는 배치 행을 backfill한다. imported event는 배치 행이 없으면 원본 시작일을 기본 배치로 해석한다.

- [ ] **Step 4: Implement ownership-safe placement service**

```java
@Transactional
public CalendarItemResponse move(
        UUID userId, ItemType type, UUID itemId,
        LocalDate scheduledDate, UUID folderId, Integer displayOrder) {
    requireOwnedItem(userId, type, itemId);
    if (scheduledDate != null && folderId != null) {
        throw new RequestValidationException("INVALID_PLACEMENT", "scheduled items cannot have a folder");
    }
    CalendarItemPlacement placement = placements.findByUserIdAndItemTypeAndItemId(userId, type, itemId)
            .orElseGet(() -> CalendarItemPlacement.create(userId, type, itemId));
    placement.move(scheduledDate, folderId, displayOrder, true, Instant.now());
    return responses.item(userId, type, itemId);
}
```

- [ ] **Step 5: Change calendar and library queries**

캘린더 조회는 배치 날짜가 범위에 있는 항목만 반환한다. 배치가 없는 imported event는 원본 시작일을 사용한다. Library 조회는 `scheduled_date IS NULL`인 imported event와 personal todo를 함께 반환한다.

- [ ] **Step 6: Run tests and commit**

Run: `cd backend && ./mvnw -Dtest=CalendarApiIntegrationTest test`

Expected: PASS.

Commit: `git commit -m "feat: persist unified calendar item placement"`

### Task 3: Todo Library UI and Whole-Card Dragging

**Files:**
- Create: `frontend/src/dashboard/TodoLibrary.tsx`
- Create: `frontend/src/dashboard/TodoLibrary.test.tsx`
- Modify: `frontend/src/dashboard/Sidebar.tsx`
- Modify: `frontend/src/dashboard/Sidebar.test.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.test.tsx`
- Modify: `frontend/src/dashboard/CalendarBoard.tsx`
- Modify: `frontend/src/dashboard/WeekBoard.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/api/calendar.ts`
- Modify: `frontend/src/styles/app.css`

**Interfaces:**
- Consumes: placement endpoint and `CalendarItem.scheduledDate/inLibrary`
- Produces: `TodoLibrary({ folders, items, onCreateTodo, onCreateFolder, onMove })`
- Produces: `moveCalendarItem(type, id, { scheduledDate, folderId, displayOrder })`

- [ ] **Step 1: Write failing library drag tests**

```tsx
expect(screen.queryByText('미분류')).not.toBeInTheDocument();
expect(screen.getByText('루트 Todo')).toBeInTheDocument();
expect(screen.getByText('📁 물리학')).toBeInTheDocument();
expect(screen.getByRole('listitem', { name: '루트 Todo' })).toHaveAttribute('draggable', 'true');
expect(screen.queryByRole('button', { name: '루트 Todo 일정 이동' })).not.toBeInTheDocument();
```

드롭 테스트는 루트 → 폴더, 폴더 → 루트, 캘린더 → 폴더, 보관함 → 주간 날짜의 callback payload를 검증한다.

- [ ] **Step 2: Run frontend tests and verify RED**

Run: `cd frontend && npm run test:run -- src/dashboard/TodoLibrary.test.tsx src/dashboard/Sidebar.test.tsx src/dashboard/DayTodoList.test.tsx src/dashboard/CalendarDrag.test.tsx`

Expected: `TodoLibrary`와 placement callback이 없어 실패.

- [ ] **Step 3: Implement API and optimistic move coordinator**

```ts
export interface PlacementInput {
  scheduledDate: string | null;
  folderId: string | null;
  displayOrder: number;
}

export function moveCalendarItem(type: CalendarItem['type'], id: string, input: PlacementInput) {
  return apiRequest<CalendarItem>(`/api/calendar-items/${type}/${id}/placement`, {
    method: 'PATCH',
    body: JSON.stringify(input),
  });
}
```

`DashboardPage`는 항목별 request sequence를 ref에 저장한다. 성공·실패 응답이 현재 sequence와 일치할 때만 상태를 확정하거나 rollback한다.

- [ ] **Step 4: Implement root/folder rendering and whole-card drag**

Todo 카드의 `<li>`에 `draggable`과 drag handlers를 두고 `::`는 `aria-hidden` span으로만 렌더링한다. 폴더 header/body와 root drop zone은 placement payload를 받으며 active drop indicator를 표시한다.

- [ ] **Step 5: Remove calendar editor folder selection**

`TodoEditor`에서 `folders`, `folderId`, `할 일 폴더` select를 제거한다. Sidebar의 `+ Todo`는 날짜 없는 personal todo를 만들고, 캘린더의 `+`는 시작 날짜가 있는 personal todo를 만든다.

- [ ] **Step 6: Run tests and commit**

Run: `cd frontend && npm run test:run -- src/dashboard/TodoLibrary.test.tsx src/dashboard/Sidebar.test.tsx src/dashboard/DayTodoList.test.tsx src/dashboard/CalendarDrag.test.tsx src/dashboard/DashboardPage.test.tsx`

Expected: PASS.

Commit: `git commit -m "feat: make todo library a bidirectional workspace"`

### Task 4: Single-Date Display, Deadlines, and Course Color Detail

**Files:**
- Create: `frontend/src/dashboard/deadline.ts`
- Create: `frontend/src/dashboard/deadline.test.ts`
- Modify: `backend/src/main/java/com/serinder/calendar/CalendarItemService.java`
- Modify: `backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java`
- Modify: `frontend/src/dashboard/CalendarBoard.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/ItemDetail.tsx`
- Modify: `frontend/src/dashboard/ItemDetail.test.tsx`
- Modify: `frontend/src/dashboard/Sidebar.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`

**Interfaces:**
- Produces: `deadlineLabel(deadlineAt: string | null, today: string): string | null`
- Consumes: existing `updateCourseColor(courseId, color)`

- [ ] **Step 1: Write failing deadline and projection tests**

```ts
expect(deadlineLabel('2026-07-26T14:59:59Z', '2026-07-23')).toBe('마감까지 3일');
expect(deadlineLabel('2026-07-23T14:59:59Z', '2026-07-23')).toBe('오늘 마감');
expect(deadlineLabel('2026-07-21T14:59:59Z', '2026-07-23')).toBe('2일 지남');
```

백엔드 테스트는 7월 20일 시작·7월 30일 마감 항목이 7월 20일 조회에만 포함되는지 확인한다.

- [ ] **Step 2: Run focused tests and verify RED**

Run: `cd frontend && npm run test:run -- src/dashboard/deadline.test.ts src/dashboard/ItemDetail.test.tsx`

Run: `cd backend && ./mvnw -Dtest=CalendarApiIntegrationTest test`

Expected: deadline helper 미존재, 기간 겹침 조회로 실패.

- [ ] **Step 3: Implement start-only query and D-day formatter**

```ts
export function deadlineLabel(deadlineAt: string | null, today: string) {
  if (!deadlineAt) return null;
  const deadline = seoulDateKey(deadlineAt);
  const days = dateDistance(today, deadline);
  if (days > 0) return `마감까지 ${days}일`;
  if (days === 0) return '오늘 마감';
  return `${Math.abs(days)}일 지남`;
}
```

`CalendarItemService`는 기간 겹침이 아니라 effective scheduled date로 조회하고 `displayOrderByDate`도 시작 날짜 하나만 생성한다.

- [ ] **Step 4: Move course palette into imported-event detail**

`ItemDetail`에 `onChangeCourseColor(courseId, color)`를 추가하고 imported event의 강좌명 아래 팔레트를 렌더링한다. Sidebar의 강좌 필터와 색상 섹션, 관련 props를 제거한다.

- [ ] **Step 5: Run tests and commit**

Run: `cd frontend && npm run test:run -- src/dashboard/deadline.test.ts src/dashboard/ItemDetail.test.tsx src/dashboard/Sidebar.test.tsx src/dashboard/DashboardPage.test.tsx`

Run: `cd backend && ./mvnw -Dtest=CalendarApiIntegrationTest test`

Expected: PASS.

Commit: `git commit -m "feat: show start-only items with deadline status"`

### Task 5: Recurring Schedule Domain

**Files:**
- Modify: `backend/src/main/resources/db/migration/V6__recurring_todos.sql`
- Create: `backend/src/main/java/com/serinder/recurrence/RecurringSchedule.java`
- Create: `backend/src/main/java/com/serinder/recurrence/RecurringScheduleRepository.java`
- Create: `backend/src/main/java/com/serinder/recurrence/RecurringScheduleService.java`
- Create: `backend/src/main/java/com/serinder/recurrence/RecurringScheduleController.java`
- Modify: `backend/src/main/java/com/serinder/todo/PersonalTodo.java`
- Modify: `backend/src/main/java/com/serinder/todo/TodoRepository.java`
- Create: `backend/src/test/java/com/serinder/recurrence/RecurringScheduleIntegrationTest.java`

**Interfaces:**
- Produces: CRUD `/api/recurring-schedules`
- Produces: `DeadlineMode { FIXED_DATE, RELATIVE }`
- Produces: `RelativeUnit { DAY, WEEK }`
- Produces: untouched-future regeneration

- [ ] **Step 1: Write failing recurrence integration tests**

고정 마감, 3일 상대 마감, 2주마다 생성, 완료·이동·수정 회차 보존, 규칙 삭제 후 보호 회차 잔존을 각각 검증한다.

```java
assertThat(created.occurrences())
    .extracting(CalendarItemResponse::title)
    .containsExactly("K-MOOC 물리학 1회차", "K-MOOC 물리학 2회차", "K-MOOC 물리학 3회차");
```

- [ ] **Step 2: Run test and verify RED**

Run: `cd backend && ./mvnw -Dtest=RecurringScheduleIntegrationTest test`

Expected: recurrence package와 API 미존재로 실패.

- [ ] **Step 3: Complete V6 schema without discarding the existing draft**

기존 `recurring_group_id` 의도를 유지하며 `recurring_schedules` 테이블과 회차의 `recurring_schedule_id`, `occurrence_number`, `detached` 필드를 추가한다. 고정·상대 마감 값과 사용자가 선택한 단위를 저장한다.

- [ ] **Step 4: Implement deterministic generation**

```java
for (LocalDate date = firstDate; !date.isAfter(repeatUntil); date = date.plusWeeks(intervalWeeks)) {
    LocalDate deadline = mode == FIXED_DATE
            ? fixedDeadline
            : date.plusDays(relativeUnit == DAY ? relativeAmount : relativeAmount * 7L);
    createOccurrence(schedule, date, deadline, occurrenceNumber++);
}
```

수정과 삭제는 `completed || placement.userModified || todo.detached` 회차를 보호하고, 그 외 미래 회차만 제거한다.

- [ ] **Step 5: Validate all rules transactionally**

interval, relative amount, date ordering, ownership을 service에서 검증한다. 생성 중 하나라도 실패하면 transaction 전체를 rollback한다.

- [ ] **Step 6: Run tests and commit**

Run: `cd backend && ./mvnw -Dtest=RecurringScheduleIntegrationTest,CalendarApiIntegrationTest test`

Expected: PASS.

Commit: `git commit -m "feat: generate protected recurring schedule occurrences"`

### Task 6: Recurring Schedule Sidebar and Editor

**Files:**
- Modify: `frontend/src/todos/RecurringTodoEditor.tsx`
- Create: `frontend/src/todos/RecurringTodoEditor.test.tsx`
- Create: `frontend/src/dashboard/RecurringScheduleList.tsx`
- Create: `frontend/src/dashboard/RecurringScheduleList.test.tsx`
- Modify: `frontend/src/dashboard/Sidebar.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/api/calendar.ts`
- Modify: `frontend/src/styles/app.css`

**Interfaces:**
- Produces: `RecurringScheduleInput`
- Produces: `get/create/update/deleteRecurringSchedule`
- Consumes: backend recurring schedule CRUD

- [ ] **Step 1: Replace the draft editor tests with approved fields**

```tsx
expect(screen.getByLabelText('기본 제목')).toBeInTheDocument();
expect(screen.getByLabelText('반복 간격')).toHaveValue(1);
expect(screen.getByRole('radio', { name: '고정 마감일' })).toBeInTheDocument();
expect(screen.getByRole('radio', { name: '시작일부터 상대 마감' })).toBeInTheDocument();
expect(screen.queryByText('반복 요일')).not.toBeInTheDocument();
expect(screen.queryByText('폴더')).not.toBeInTheDocument();
```

- [ ] **Step 2: Run tests and verify RED**

Run: `cd frontend && npm run test:run -- src/todos/RecurringTodoEditor.test.tsx src/dashboard/RecurringScheduleList.test.tsx`

Expected: 기존 초안 필드가 승인 설계와 달라 실패.

- [ ] **Step 3: Implement typed API and editor**

`RecurringScheduleInput`은 `baseTitle`, `firstDate`, `intervalWeeks`, `repeatUntil`, `deadlineMode`, `fixedDeadline`, `relativeAmount`, `relativeUnit`, `color`, `important`, `note`를 가진다. conditional field와 오류 문구에 접근 가능한 label을 사용한다.

- [ ] **Step 4: Implement collapsible schedule list**

Sidebar에 다음 회차와 `+ 반복 일정`을 표시한다. 선택 시 editor modal을 열고 저장·삭제 후 일정, 보관함, 반복 규칙 목록을 모두 새로고침한다.

- [ ] **Step 5: Run tests and commit**

Run: `cd frontend && npm run test:run -- src/todos/RecurringTodoEditor.test.tsx src/dashboard/RecurringScheduleList.test.tsx src/dashboard/Sidebar.test.tsx src/dashboard/DashboardPage.test.tsx`

Expected: PASS.

Commit: `git commit -m "feat: manage recurring schedules from the sidebar"`

### Task 7: Weekly Motion and Cross-Surface Integration

**Files:**
- Modify: `frontend/src/dashboard/WeekBoard.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/CalendarDrag.test.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/styles/app.css`
- Modify: `frontend/src/styles/app.test.ts`

**Interfaces:**
- Consumes: common placement move coordinator
- Produces: stable vertical week transition keyed by `weekStart`

- [ ] **Step 1: Add failing direction and cross-surface tests**

이전 주는 `week-board-up`, 다음 주는 `week-board-down`을 사용하고, `key={weekStart}`로 새 animation instance를 만드는지 검증한다. CalendarDrag 테스트는 monthly day cell, weekly empty column, library folder에 같은 imported event key를 드롭한다.

- [ ] **Step 2: Run tests and verify RED**

Run: `cd frontend && npm run test:run -- src/dashboard/CalendarDrag.test.tsx src/dashboard/DashboardPage.test.tsx src/styles/app.test.ts`

Expected: library drop와 재실행 가능한 transition 계약이 없어 실패.

- [ ] **Step 3: Implement animation and final drop feedback**

week content에 방향별 enter class를 적용하고 220ms cubic-bezier transition을 사용한다. active date/folder/slot은 색상과 삽입선으로 결과를 미리 보여준다. `prefers-reduced-motion: reduce`에서는 animation과 transition을 `none`으로 설정한다.

- [ ] **Step 4: Run full frontend suite and commit**

Run: `cd frontend && npm run test:run && npm run build`

Expected: 모든 테스트와 production build PASS.

Commit: `git commit -m "feat: smooth weekly navigation and cross-surface drops"`

### Task 8: End-to-End Verification and Cleanup

**Files:**
- Modify only when a failing verification exposes a scoped defect.
- Preserve unrelated untracked authentication test and historical plan files.

**Interfaces:**
- Verifies all previous task contracts together.

- [ ] **Step 1: Run backend verification**

Run: `cd backend && ./mvnw clean verify`

Expected: `BUILD SUCCESS`, failures 0, errors 0.

- [ ] **Step 2: Run frontend verification**

Run: `cd frontend && npm run test:run && npm run build`

Expected: all Vitest files pass and Vite production build completes.

- [ ] **Step 3: Run browser QA at desktop width**

Verify monthly date fields, bookmark sidebar, profile menu, weekly seven-column layout, week motion, root/folder drag, calendar ↔ library drag, course palette, D-day labels, and recurring schedule regeneration at 1280px or wider.

- [ ] **Step 4: Inspect final diff and commit scoped fixes**

Run: `git diff --check && git status --short`

Expected: no whitespace errors; only in-scope files and pre-existing unrelated untracked files remain.

Commit: `git commit -m "test: verify calendar placement workflows"`
