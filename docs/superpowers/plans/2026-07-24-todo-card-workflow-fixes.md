# Todo Card Workflow Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. This plan must be executed by the primary agent only; do not dispatch subagents.

**Goal:** Todo 카드 드래그, ICS 삭제 정책, 폴더 삭제, Todo 생성·편집·정렬 흐름을 요청 사양에 맞춘다.

**Architecture:** Personal Todo의 선택 과목은 `subject`로 저장하고 공통 CalendarItem 응답의 `courseName`으로 노출한다. 카드 드래그는 격리된 DOM 복제 프리뷰를 사용하며, 사이드바에서 여는 편집 UI는 body portal 중앙 모달로 분리한다. 상태 변경 응답은 사용자 배치 정보를 보존해 병합한다.

**Tech Stack:** Spring Boot 3.5, Java 21, PostgreSQL/Flyway, React 19, TypeScript, Vitest/Testing Library.

## Global Constraints

- 서브 에이전트를 사용하지 않는다.
- 기존 미추적 사용자 파일을 변경하거나 삭제하지 않는다.
- ICS 가져온 일정은 삭제할 수 없다.
- Personal Todo의 비어 있는 과목 표시는 `미분류•기타`다.

---

### Task 1: 카드 전용 드래그 프리뷰

**Files:**
- Modify: `frontend/src/dashboard/dragPreview.ts`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/styles/app.css`
- Test: `frontend/src/dashboard/CalendarDrag.test.tsx`
- Test: `frontend/src/dashboard/TodoLibrary.test.tsx`

- [ ] 원본 카드보다 큰 긴 제목을 가진 테스트에서 드래그 이미지가 별도 복제 카드이고 실제 카드 크기로 고정되는 실패 테스트를 작성한다.
- [ ] 대상 테스트를 실행해 현재 원본 요소가 사용되어 실패하는지 확인한다.
- [ ] 격리 호스트, 카드 복제, 크기 고정, overflow/paint 제한, drag 종료 후 정리를 구현한다.
- [ ] 달력·보관함 드래그 테스트를 통과시킨다.

### Task 2: ICS 일정 삭제 기능 제거

**Files:**
- Delete: `backend/src/main/java/com/serinder/event/EventService.java`
- Modify: `backend/src/main/java/com/serinder/event/EventController.java`
- Modify: `backend/src/main/java/com/serinder/event/ImportedEvent.java`
- Modify: `backend/src/main/java/com/serinder/calendarimport/CalendarImportTransactionService.java`
- Create: `backend/src/main/resources/db/migration/V13__todo_subject_and_remove_event_deletion.sql`
- Modify: `frontend/src/api/calendar.ts`
- Modify: `frontend/src/dashboard/ItemContextMenu.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Test: `backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java`
- Test: `backend/src/test/java/com/serinder/calendarimport/CalendarImportServiceTest.java`
- Test: `frontend/src/dashboard/ItemContextMenu.test.tsx`

- [ ] 가져온 일정 메뉴에 삭제가 없고 DELETE API가 허용되지 않는 테스트를 먼저 작성한다.
- [ ] 테스트가 기존 삭제 기능 때문에 실패하는지 확인한다.
- [ ] 프론트 삭제 호출·메뉴와 백엔드 endpoint/service/tombstone 코드를 제거한다.
- [ ] V13에서 기존 `DELETED`를 `ACTIVE`로 바꾸고 상태 제약을 ACTIVE/ARCHIVED로 되돌린다.
- [ ] 대상 테스트를 통과시킨다.

### Task 3: 과목명과 폴더 삭제

**Files:**
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `backend/src/main/java/com/serinder/todo/TodoFolderService.java`
- Modify: `backend/src/main/java/com/serinder/todo/TodoRepository.java`
- Create: `backend/src/main/java/com/serinder/todo/TodoDeletionService.java`
- Test: `frontend/src/dashboard/DayTodoList.test.tsx`
- Test: `frontend/src/dashboard/TodoLibrary.test.tsx`
- Test: `backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java`

- [ ] 긴 강좌명의 한 줄 hover 이동과 폴더 삭제 경고·cascade 실패 테스트를 작성한다.
- [ ] 실패를 확인한 뒤 강좌명에 공통 OverflowTitle을 적용한다.
- [ ] Todo 삭제 로직을 공유 서비스로 추출하고 폴더 Todo 전체를 같은 경로로 삭제한다.
- [ ] 폴더 경고를 중앙 포털 모달로 구현하고 낙관적 상태에서도 내부 Todo를 제거한다.
- [ ] 대상 테스트를 통과시킨다.

### Task 4: Todo 과목 모델과 생성 흐름

**Files:**
- Modify: `backend/src/main/java/com/serinder/todo/PersonalTodo.java`
- Modify: `backend/src/main/java/com/serinder/todo/TodoController.java`
- Modify: `backend/src/main/java/com/serinder/todo/TodoService.java`
- Modify: `backend/src/main/java/com/serinder/calendar/CalendarItemService.java`
- Modify: `frontend/src/api/calendar.ts`
- Modify: `frontend/src/todos/TodoEditor.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/Sidebar.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Test: `backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java`
- Test: `frontend/src/todos/TodoEditor.test.tsx`
- Test: `frontend/src/dashboard/DashboardPage.test.tsx`

- [ ] subject 저장·기본 표시·자동완성·생성 후 목록 전환·보관함 중앙 생성 모달의 실패 테스트를 작성한다.
- [ ] V13의 nullable `subject varchar(200)`와 엔티티/API 왕복을 구현한다.
- [ ] TodoEditor에 선택 입력과 course datalist를 추가한다.
- [ ] 날짜 생성은 저장 후 해당 날짜 TodayPanel로 전환하고, 보관함 생성은 중앙 모달에서 library API를 호출한다.
- [ ] 대상 테스트를 통과시킨다.

### Task 5: 편집 모달과 순서 안정성

**Files:**
- Modify: `frontend/src/todos/TodoEditor.tsx`
- Modify: `frontend/src/dashboard/ItemDetail.tsx`
- Modify: `frontend/src/dashboard/RecurringSchedules.tsx`
- Modify: `frontend/src/dashboard/WeeklyItemDialog.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/styles/app.css`
- Test: `frontend/src/todos/TodoEditor.test.tsx`
- Test: `frontend/src/dashboard/RecurringSchedules.test.tsx`
- Test: `frontend/src/dashboard/DashboardPage.test.tsx`

- [ ] 삭제 버튼 위치·닫기 크기·portal 중앙 렌더링·완료 후 순서 보존 실패 테스트를 작성한다.
- [ ] Todo 삭제 진입 버튼을 헤더로 옮기고 공통 크기 클래스를 적용한다.
- [ ] 반복 일정 폼을 body portal로 렌더링한다.
- [ ] 완료·중요 상태 응답 병합 시 날짜별 순서와 placement 필드를 보존한다.
- [ ] 대상 테스트를 통과시킨다.

### Task 6: 전체 검증과 통합

**Files:**
- Verify all changed files.

- [ ] `npm test -- --run`을 실행해 전체 프론트 테스트를 확인한다.
- [ ] `npm run build`를 실행해 프로덕션 빌드를 확인한다.
- [ ] `./mvnw test`를 실행해 전체 백엔드와 Flyway V13을 확인한다.
- [ ] 실제 브라우저에서 드래그 프리뷰, 생성 모달, 폴더 경고, 완료 순서를 점검한다.
- [ ] 변경사항을 커밋하고 `main`에 fast-forward 병합한 뒤 동일 검증을 반복한다.
