# Serinder MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a desktop-first web service where students sign in, import a Sejong eCampus ICS file, manage imported schedules as completable work, and create personal todos without losing state on re-import.

**Architecture:** A React and TypeScript single-page application calls a Spring Boot REST API on the same site origin. Spring Security stores authentication in an HttpOnly server session, PostgreSQL is the system of record, and the calendar import module parses ICS into immutable source events while keeping user state in separate records.

**Tech Stack:** Java 21, Spring Boot, Spring MVC, Spring Security, Spring Data JPA, Flyway, PostgreSQL, ical4j, Maven, React 19.2, TypeScript, Vite, FullCalendar 6, Vitest, React Testing Library, Testcontainers, Playwright, Docker Compose

## Global Constraints

- Prioritize the desktop dashboard; mobile only needs a non-breaking responsive fallback.
- Use general email/password signup without email verification in the MVP.
- Persist authentication in an HttpOnly session cookie; never store an auth token in browser storage.
- Keep CSRF protection enabled for every state-changing browser request.
- Store date-time instants in UTC and render them in `Asia/Seoul`; preserve date-only events as all-day items.
- Limit an ICS upload to 5MB and 5,000 VEVENT entries.
- Treat imported titles and dates as immutable user-facing source fields; only completion and notes are editable.
- Keep imported source data separate from completion state and personal todos.
- Never persist the raw ICS file or the user's local path.
- Do not implement calendar-URL sync, email verification, social login, notifications, or mobile-first polish in this plan.
- Never log calendar URLs, authentication tokens, passwords, or raw ICS contents.

---

## Planned File Structure

```text
backend/
  pom.xml
  src/main/java/com/serinder/
    SerinderApplication.java
    common/{ApiError,GlobalExceptionHandler}.java
    auth/{AuthController,AuthService,SecurityConfig,User,UserRepository}.java
    calendarimport/{CalendarImportController,CalendarImportService,CalendarImportTransactionService,ImportHistoryService,IcsParser}.java
    calendarimport/model/{ParsedCalendar,ParsedEvent,SkippedEvent,ImportResult}.java
    course/{Course,CourseController,CourseRepository,CourseService}.java
    event/{ImportedEvent,EventController,EventRepository,EventState,EventStateRepository}.java
    calendar/{CalendarItemController,CalendarItemService,CalendarItemResponse}.java
    todo/{PersonalTodo,TodoController,TodoRepository,TodoService}.java
  src/main/resources/{application.yml,db/migration/V1__initial_schema.sql,db/migration/V2__calendar_domain.sql}
  src/test/java/com/serinder/...
frontend/
  package.json
  vite.config.ts
  src/
    api/{client,auth,calendar}.ts
    auth/{AuthProvider,AuthPage}.tsx
    import/{ImportDialog,ImportResult}.tsx
    dashboard/{DashboardPage,Sidebar,CalendarBoard,TodayPanel,ItemDetail}.tsx
    todos/TodoEditor.tsx
    styles/{tokens,app}.css
    test/setup.ts
  e2e/serinder-flow.spec.ts
compose.yml
README.md
```

Each Java package owns its controller, service, persistence, and request/response types. Cross-package calls use services or explicit response records, never repositories from another package. Frontend API files own transport details; components consume typed functions and do not call `fetch` directly.

---

### Task 1: Bootstrap the Spring, React, and PostgreSQL workspace

**Files:**
- Create: `backend/pom.xml`
- Create: `backend/src/main/java/com/serinder/SerinderApplication.java`
- Create: `backend/src/main/resources/application.yml`
- Create: `backend/src/test/java/com/serinder/SerinderApplicationTest.java`
- Create: `frontend/package.json` and Vite React TypeScript scaffold
- Create: `frontend/vite.config.ts`
- Create: `frontend/src/App.tsx`
- Create: `frontend/src/App.test.tsx`
- Create: `frontend/src/test/setup.ts`
- Create: `compose.yml`

**Interfaces:**
- Consumes: approved design only.
- Produces: Spring application on port `8080`, Vite application on port `5173`, `/api` development proxy, PostgreSQL service named `db` on port `5432`.

- [ ] **Step 1: Write failing backend and frontend smoke tests**

```java
@SpringBootTest
class SerinderApplicationTest {
    @Autowired ApplicationContext context;

    @Test void createsApplicationContext() {
        assertThat(context).isNotNull();
    }
}
```

```tsx
import { render, screen } from '@testing-library/react';
import App from './App';

it('renders the product name', () => {
  render(<App />);
  expect(screen.getByRole('heading', { name: '세린더' })).toBeInTheDocument();
});
```

- [ ] **Step 2: Run both tests and verify the missing projects fail**

Run: `cd backend && ./mvnw test`
Expected: FAIL because `pom.xml` and the Maven wrapper do not exist.

Run: `cd frontend && npm test -- --run`
Expected: FAIL because `package.json` does not exist.

- [ ] **Step 3: Create the minimal runnable workspace**

Use Spring Boot with `spring-boot-starter-web`, `security`, `data-jpa`, `validation`, `flyway-core`, PostgreSQL, ical4j, Testcontainers, and `spring-security-test`. Generate and commit `mvnw`, `.mvn/wrapper`, `package-lock.json`, and a Vite React TypeScript app. Configure the frontend scripts exactly as follows:

```json
{
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "test": "vitest",
    "test:run": "vitest run",
    "e2e": "playwright test"
  }
}
```

Configure `vite.config.ts` so `/api` proxies to `http://localhost:8080`, and configure `application.yml` with environment-backed datasource values defaulting to `jdbc:postgresql://localhost:5432/serinder`, user `serinder`, password `serinder`. Set JPA schema validation and Flyway migration on startup.

Create `compose.yml` with PostgreSQL, a named volume, database `serinder`, user `serinder`, password `serinder`, and a `pg_isready` health check.

- [ ] **Step 4: Verify the workspace**

Run: `docker compose up -d db && cd backend && ./mvnw test`
Expected: PASS with one backend test.

Run: `cd frontend && npm run test:run && npm run build`
Expected: PASS with one frontend test and a successful TypeScript production build.

- [ ] **Step 5: Commit**

```bash
git add backend frontend compose.yml
git commit -m "chore: bootstrap Serinder workspace"
```

---

### Task 2: Implement email/password session authentication

**Files:**
- Create: `backend/src/main/resources/db/migration/V1__initial_schema.sql`
- Create: `backend/src/main/java/com/serinder/auth/User.java`
- Create: `backend/src/main/java/com/serinder/auth/UserRepository.java`
- Create: `backend/src/main/java/com/serinder/auth/AuthService.java`
- Create: `backend/src/main/java/com/serinder/auth/AuthController.java`
- Create: `backend/src/main/java/com/serinder/auth/SecurityConfig.java`
- Create: `backend/src/main/java/com/serinder/common/ApiError.java`
- Create: `backend/src/main/java/com/serinder/common/GlobalExceptionHandler.java`
- Test: `backend/src/test/java/com/serinder/auth/AuthControllerTest.java`

**Interfaces:**
- Consumes: PostgreSQL and Spring application from Task 1.
- Produces: `POST /api/auth/signup`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `GET /api/auth/csrf`; `CurrentUserResponse(UUID id, String email)`.

- [ ] **Step 1: Write authentication API tests**

```java
@SpringBootTest
@AutoConfigureMockMvc
class AuthControllerTest {
    @Autowired MockMvc mvc;

    @Test void signupCreatesAuthenticatedSession() throws Exception {
        mvc.perform(post("/api/auth/signup")
                .with(csrf())
                .contentType(APPLICATION_JSON)
                .content("{\"email\":\"student@example.com\",\"password\":\"strong-pass-123\"}"))
            .andExpect(status().isCreated())
            .andExpect(jsonPath("$.email").value("student@example.com"))
            .andExpect(cookie().exists("JSESSIONID"));
    }

    @Test void duplicateEmailReturnsConflict() throws Exception {
        signup("student@example.com");
        mvc.perform(post("/api/auth/signup").with(csrf())
                .contentType(APPLICATION_JSON)
                .content("{\"email\":\"STUDENT@example.com\",\"password\":\"strong-pass-123\"}"))
            .andExpect(status().isConflict())
            .andExpect(jsonPath("$.code").value("EMAIL_ALREADY_EXISTS"));
    }
}
```

- [ ] **Step 2: Run the focused test and confirm failure**

Run: `cd backend && ./mvnw -Dtest=AuthControllerTest test`
Expected: FAIL with `404` because the auth controller does not exist.

- [ ] **Step 3: Implement authentication and session persistence**

Create the `users` table with UUID primary key, normalized unique email, password hash, `email_verified boolean not null default false`, and timestamps. Implement `AuthService.signup` with lowercase-trim normalization, a 12-character minimum password, and `PasswordEncoder` hashing.

Implement JSON login with `AuthenticationManager` and explicitly save the successful authentication:

```java
Authentication result = authenticationManager.authenticate(
    UsernamePasswordAuthenticationToken.unauthenticated(request.email(), request.password()));
SecurityContext context = SecurityContextHolder.createEmptyContext();
context.setAuthentication(result);
securityContextRepository.saveContext(context, servletRequest, servletResponse);
```

Use `CookieCsrfTokenRepository.withHttpOnlyFalse()` for the CSRF cookie, keep `JSESSIONID` HttpOnly, allow only auth endpoints before authentication, and return `401` JSON instead of HTML redirects. Use `ApiError(String code, String message, Map<String,String> fieldErrors, String traceId)` for all errors.

- [ ] **Step 4: Verify authentication behavior and the full backend suite**

Run: `cd backend && ./mvnw -Dtest=AuthControllerTest test`
Expected: PASS for signup, duplicate normalization, login, logout, current-user, invalid password, and missing-CSRF cases.

Run: `cd backend && ./mvnw test`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/src/main backend/src/test
git commit -m "feat: add session authentication"
```

---

### Task 3: Create the calendar domain and enforce user isolation

**Files:**
- Create: `backend/src/main/resources/db/migration/V2__calendar_domain.sql`
- Create: `backend/src/main/java/com/serinder/course/{Course,CourseRepository}.java`
- Create: `backend/src/main/java/com/serinder/event/{ImportedEvent,EventRepository,EventState,EventStateRepository}.java`
- Create: `backend/src/main/java/com/serinder/todo/{PersonalTodo,TodoRepository}.java`
- Create: `backend/src/main/java/com/serinder/calendarimport/{ImportHistory,ImportHistoryRepository}.java`
- Test: `backend/src/test/java/com/serinder/event/UserIsolationRepositoryTest.java`

**Interfaces:**
- Consumes: `User.id` from Task 2.
- Produces: repository methods that always require `userId`, including `findByIdAndUserId`, `findByUserIdAndSourceUid`, and range queries.

- [ ] **Step 1: Write repository tests for ownership and uniqueness**

```java
@DataJpaTest
@Testcontainers
class UserIsolationRepositoryTest {
    @Test void sameSourceUidIsUniquePerUserButAllowedAcrossUsers() {
        ImportedEvent first = events.save(event(userA, "224726@ecampus.sejong.ac.kr"));
        assertThat(events.findByIdAndUserId(first.getId(), userB.getId())).isEmpty();
        assertThatCode(() -> events.saveAndFlush(event(userB, first.getSourceUid())))
            .doesNotThrowAnyException();
        assertThatThrownBy(() -> events.saveAndFlush(event(userA, first.getSourceUid())))
            .isInstanceOf(DataIntegrityViolationException.class);
    }
}
```

- [ ] **Step 2: Run the repository test and confirm failure**

Run: `cd backend && ./mvnw -Dtest=UserIsolationRepositoryTest test`
Expected: FAIL because calendar tables and entities do not exist.

- [ ] **Step 3: Add schema, entities, enums, and ownership-safe repositories**

Create a new V2 migration rather than editing the already-applied V1 migration. Add tables `courses`, `import_histories`, `imported_events`, `event_states`, and `personal_todos` with UUID identifiers and foreign keys to `users`. Add these exact constraints:

```sql
unique (user_id, normalized_name),
unique (user_id, source_uid),
unique (user_id, event_id)
```

Use `timestamptz` for instants, nullable `ends_at`, boolean `all_day`, and enums represented as constrained strings. Define source status as `ACTIVE` or `ARCHIVED`, import status as `PROCESSING`, `SUCCEEDED`, or `FAILED`. Every repository lookup and update accepts the authenticated `userId`; no controller may call an unscoped `findById`.

- [ ] **Step 4: Verify schema and isolation**

Run: `cd backend && ./mvnw -Dtest=UserIsolationRepositoryTest test`
Expected: PASS against Testcontainers PostgreSQL.

Run: `cd backend && ./mvnw test`
Expected: PASS with Flyway schema validation.

- [ ] **Step 5: Commit**

```bash
git add backend/src/main backend/src/test
git commit -m "feat: add isolated calendar domain"
```

---

### Task 4: Parse and normalize eCampus ICS files

**Files:**
- Create: `backend/src/main/java/com/serinder/calendarimport/IcsParser.java`
- Create: `backend/src/main/java/com/serinder/calendarimport/model/ParsedCalendar.java`
- Create: `backend/src/main/java/com/serinder/calendarimport/model/ParsedEvent.java`
- Create: `backend/src/main/java/com/serinder/calendarimport/model/SkippedEvent.java`
- Create: `backend/src/main/java/com/serinder/calendarimport/InvalidCalendarException.java`
- Test: `backend/src/test/java/com/serinder/calendarimport/IcsParserTest.java`
- Test fixture: `backend/src/test/resources/icalexport.ics`

**Interfaces:**
- Consumes: raw upload `InputStream` only during the request.
- Produces: `ParsedCalendar(List<ParsedEvent> events, List<SkippedEvent> skipped)`, `SkippedEvent(Integer sequence, String summary, String reason)`, and `ParsedEvent(String uid, String summary, String description, Instant startsAt, Instant endsAt, boolean allDay, String category, Instant sourceLastModified)`.

- [ ] **Step 1: Add parser tests using the supplied sample and edge fixtures**

```java
@Test void parsesMoodleUtcEventIntoInstant() {
    ParsedCalendar result = parser.parse(resource("/icalexport.ics"));
    ParsedEvent event = result.events().getFirst();
    assertThat(event.uid()).isEqualTo("224726@ecampus.sejong.ac.kr");
    assertThat(event.category()).isEqualTo("[2026-1] 온라인학습법특강");
    assertThat(event.startsAt()).isEqualTo(Instant.parse("2026-07-31T14:59:00Z"));
}

@Test void skipsAnEventWithoutUidAndReportsTheReason() {
    ParsedCalendar result = parser.parse(bytes(calendarWithEventWithoutUid()));
    assertThat(result.events()).isEmpty();
    assertThat(result.skipped()).extracting(SkippedEvent::reason)
        .containsExactly("UID_MISSING");
}
```

Also test folded lines, escaped commas, `TZID=Asia/Seoul`, date-only values, missing `DTEND`, missing `DTSTART`, malformed calendar syntax, and more than 5,000 events.

- [ ] **Step 2: Run the parser test and confirm failure**

Run: `cd backend && ./mvnw -Dtest=IcsParserTest test`
Expected: FAIL because `IcsParser` does not exist.

- [ ] **Step 3: Implement the parser adapter**

Use ical4j `CalendarBuilder` and extract only `VEVENT` components. Apply this normalization table exactly:

```text
UID missing             -> skip with UID_MISSING
DTSTART missing         -> skip with START_MISSING
SUMMARY missing/blank   -> "제목 없는 일정"
DESCRIPTION missing     -> ""
CATEGORIES missing      -> "미분류"
DTEND missing           -> null
DATE value              -> allDay=true, start at Seoul date boundary for transport
UTC/TZID date-time      -> convert to Instant
LAST-MODIFIED missing   -> null
```

Wrap structural parse failures as `InvalidCalendarException("INVALID_ICS")`. Count VEVENT entries before returning and reject counts above 5,000. Never log raw properties or file contents.

- [ ] **Step 4: Verify parser behavior**

Run: `cd backend && ./mvnw -Dtest=IcsParserTest test`
Expected: PASS for the real sample and all edge cases.

- [ ] **Step 5: Commit**

```bash
git add backend/src/main/java/com/serinder/calendarimport backend/src/test
git commit -m "feat: parse eCampus ICS calendars"
```

---

### Task 5: Import snapshots and preserve user state

**Files:**
- Create: `backend/src/main/java/com/serinder/calendarimport/CalendarImportService.java`
- Create: `backend/src/main/java/com/serinder/calendarimport/CalendarImportTransactionService.java`
- Create: `backend/src/main/java/com/serinder/calendarimport/ImportHistoryService.java`
- Create: `backend/src/main/java/com/serinder/calendarimport/CalendarImportController.java`
- Create: `backend/src/main/java/com/serinder/calendarimport/model/ImportResult.java`
- Test: `backend/src/test/java/com/serinder/calendarimport/CalendarImportServiceTest.java`
- Test: `backend/src/test/java/com/serinder/calendarimport/CalendarImportControllerTest.java`

**Interfaces:**
- Consumes: `IcsParser.parse(InputStream)` and ownership-safe repositories.
- Produces: `ImportResult(int created, int updated, int archived, int restored, int skipped, List<SkippedEvent> skippedEvents)` and `POST /api/calendar-imports`.

- [ ] **Step 1: Write merge and HTTP boundary tests**

```java
@Test void reimportUpdatesSourceButPreservesCompletionAndNote() {
    ImportResult first = service.importCalendar(userId, file("initial.ics"));
    completeAndNote(userId, uid, "시험 전에 복습");
    ImportResult second = service.importCalendar(userId, file("changed-title-and-time.ics"));

    ImportedEvent event = events.findByUserIdAndSourceUid(userId, uid).orElseThrow();
    EventState state = states.findByUserIdAndEventId(userId, event.getId()).orElseThrow();
    assertThat(second.updated()).isEqualTo(1);
    assertThat(event.getSummary()).isEqualTo("변경된 학교 제목");
    assertThat(state.isCompleted()).isTrue();
    assertThat(state.getNote()).isEqualTo("시험 전에 복습");
}
```

Test identical re-import, disappearance to `ARCHIVED`, reappearance to `ACTIVE`, empty calendar rejection, 5MB rejection, skipped item reporting, rollback on persistence failure, and simultaneous imports for one user.

- [ ] **Step 2: Run import tests and confirm failure**

Run: `cd backend && ./mvnw -Dtest=CalendarImportServiceTest,CalendarImportControllerTest test`
Expected: FAIL because the service and endpoint do not exist.

- [ ] **Step 3: Implement transactional snapshot import**

Use `CalendarImportService` as a non-transactional coordinator. `ImportHistoryService.start`, `succeed`, and `fail` each use `REQUIRES_NEW` so `PROCESSING`, `SUCCEEDED`, and `FAILED` history states survive independently of event rollback. `CalendarImportTransactionService.importSnapshot` owns the event transaction, acquires a PostgreSQL transaction advisory lock derived from the user UUID, parses without storing bytes, upserts courses by normalized name, and upserts source events by `(user_id, source_uid)`. Update only source-owned fields. Never modify `event_states` during source updates.

After processing every parsed UID, archive active imported events for that user whose UID is absent from the non-empty snapshot; restore matching archived rows. On return, the coordinator records `SUCCEEDED` with counts. On any exception, it records `FAILED` with a sanitized error code and rethrows. Convert invalid files to `400`, oversize to `413`, concurrent imports to `409`, and unexpected failures to a traced `500` while rolling back event changes.

- [ ] **Step 4: Verify import semantics and full backend regression**

Run: `cd backend && ./mvnw -Dtest=CalendarImportServiceTest,CalendarImportControllerTest test`
Expected: PASS.

Run: `cd backend && ./mvnw test`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/src/main backend/src/test
git commit -m "feat: import calendar snapshots safely"
```

---

### Task 6: Add calendar items, completion, courses, and personal todo APIs

**Files:**
- Create: `backend/src/main/java/com/serinder/calendar/{CalendarItemController,CalendarItemService,CalendarItemResponse}.java`
- Create: `backend/src/main/java/com/serinder/event/{EventController,EventStateService}.java`
- Create: `backend/src/main/java/com/serinder/todo/{TodoController,TodoService}.java`
- Create: `backend/src/main/java/com/serinder/course/{CourseController,CourseService}.java`
- Test: `backend/src/test/java/com/serinder/calendar/CalendarApiIntegrationTest.java`

**Interfaces:**
- Consumes: authenticated user ID and domain repositories.
- Produces: the approved `/api/calendar-items`, `/api/events/{id}`, `/api/events/{id}/state`, `/api/todos`, and `/api/courses` contracts.

- [ ] **Step 1: Write integration tests for the unified calendar response**

```java
@Test void calendarItemsMixImportedEventsAndTodosWithoutLeakingOtherUsers() throws Exception {
    mvc.perform(get("/api/calendar-items")
            .session(sessionFor(userA))
            .param("from", "2026-07-01T00:00:00Z")
            .param("to", "2026-08-01T00:00:00Z"))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$[*].type", containsInAnyOrder("IMPORTED_EVENT", "PERSONAL_TODO")))
        .andExpect(jsonPath("$[*].ownerId").doesNotExist());
}

@Test void otherUsersEventLooksMissing() throws Exception {
    mvc.perform(patch("/api/events/" + userBEventId + "/state")
            .session(sessionFor(userA)).with(csrf())
            .contentType(APPLICATION_JSON)
            .content("{\"completed\":true,\"note\":\"x\"}"))
        .andExpect(status().isNotFound());
}
```

Test date range validation, course filters, completed filtering, completion timestamps, note length, todo CRUD, course color validation, and imported source-field immutability.

- [ ] **Step 2: Run API tests and confirm failure**

Run: `cd backend && ./mvnw -Dtest=CalendarApiIntegrationTest test`
Expected: FAIL with `404` responses.

- [ ] **Step 3: Implement scoped services and response union**

Define `CalendarItemResponse` with common fields `type`, `id`, `title`, `startsAt`, `endsAt`, `allDay`, `completed`, `note`, `color`, plus nullable `courseId` and `courseName`. Query imported events and todos independently with `userId` and requested UTC range, map them to the union, and sort by all-day first, then start/due instant, then title.

For imported events, expose source fields as reads only and allow `completed` plus a maximum 2,000-character note. For personal todos, require a 1–200 character title, optional 2,000-character note, and a due date/time or all-day date. Accept course colors only as six-digit hex values.

- [ ] **Step 4: Verify APIs and user isolation**

Run: `cd backend && ./mvnw -Dtest=CalendarApiIntegrationTest test`
Expected: PASS.

Run: `cd backend && ./mvnw test`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/src/main backend/src/test
git commit -m "feat: expose calendar and todo APIs"
```

---

### Task 7: Build the React API client and authentication screens

**Files:**
- Create: `frontend/src/api/{client,auth}.ts`
- Create: `frontend/src/auth/{AuthProvider,AuthPage}.tsx`
- Modify: `frontend/src/App.tsx`
- Create: `frontend/src/styles/{tokens,app}.css`
- Test: `frontend/src/auth/AuthPage.test.tsx`

**Interfaces:**
- Consumes: auth endpoints from Task 2.
- Produces: `apiRequest<T>(path, init)`, `useAuth()` with `user`, `loading`, `signup`, `login`, `logout`, and an authenticated application shell.

- [ ] **Step 1: Write authentication UI tests**

```tsx
it('signs in and opens the authenticated app', async () => {
  server.use(http.post('/api/auth/login', () =>
    HttpResponse.json({ id: 'user-1', email: 'student@example.com' })));
  render(<App />);
  await user.type(screen.getByLabelText('이메일'), 'student@example.com');
  await user.type(screen.getByLabelText('비밀번호'), 'strong-pass-123');
  await user.click(screen.getByRole('button', { name: '로그인' }));
  expect(await screen.findByText('내 일정')).toBeInTheDocument();
});
```

Test signup password confirmation, duplicate email message, invalid login, loading state, logout, and restoration through `/api/auth/me`.

- [ ] **Step 2: Run the focused frontend test and confirm failure**

Run: `cd frontend && npm run test:run -- src/auth/AuthPage.test.tsx`
Expected: FAIL because the auth provider and page do not exist.

- [ ] **Step 3: Implement CSRF-aware transport and auth UI**

Before the first mutation, call `/api/auth/csrf`, read the `XSRF-TOKEN` cookie, and send it as `X-XSRF-TOKEN`. Always set `credentials: 'include'`. Parse `ApiError`; on `401`, clear auth state and emit an `auth-expired` event without recursively retrying.

Build accessible login and signup forms with Korean labels, inline field errors, disabled submission while pending, and focus transfer to the first error. Use CSS variables for the approved burgundy accent, navy text, course colors, spacing, and panel borders.

- [ ] **Step 4: Verify authentication UI and production build**

Run: `cd frontend && npm run test:run -- src/auth/AuthPage.test.tsx`
Expected: PASS.

Run: `cd frontend && npm run test:run && npm run build`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src frontend/package.json frontend/package-lock.json
git commit -m "feat: add React authentication flow"
```

---

### Task 8: Add ICS upload and import-result experience

**Files:**
- Create: `frontend/src/api/calendar.ts`
- Create: `frontend/src/import/{ImportDialog,ImportResult}.tsx`
- Create: `frontend/src/import/ImportDialog.test.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `POST /api/calendar-imports` and `ImportResult` from Task 5.
- Produces: `uploadCalendar(file: File): Promise<ImportResult>` and an empty-state/import dialog that invalidates calendar data after success.

- [ ] **Step 1: Write upload interaction tests**

```tsx
it('uploads an ICS and presents the merge counts', async () => {
  server.use(http.post('/api/calendar-imports', () => HttpResponse.json({
    created: 7, updated: 0, archived: 0, restored: 0, skipped: 0, skippedEvents: []
  })));
  render(<ImportDialog open onClose={vi.fn()} onImported={vi.fn()} />);
  await user.upload(screen.getByLabelText('ICS 파일'),
    new File(['BEGIN:VCALENDAR\nEND:VCALENDAR'], 'icalexport.ics', { type: 'text/calendar' }));
  await user.click(screen.getByRole('button', { name: '일정 가져오기' }));
  expect(await screen.findByText('새 일정 7개')).toBeInTheDocument();
});
```

Test drag-and-drop, wrong extension, over-5MB client check, server parse error, skipped-event disclosure, archived-count warning, retry, and dialog focus trapping.

- [ ] **Step 2: Run the import UI tests and confirm failure**

Run: `cd frontend && npm run test:run -- src/import/ImportDialog.test.tsx`
Expected: FAIL because the import dialog does not exist.

- [ ] **Step 3: Implement import UI states**

Use a hidden file input plus drop zone accepting `.ics,text/calendar`. Do not read or retain file contents in browser storage. Present states `idle`, `ready`, `uploading`, `success`, and `error`. The success view states created, changed, archived, restored, and skipped counts in Korean, lists skipped reasons, and gives archived counts a prominent warning style.

- [ ] **Step 4: Verify upload UX and regression tests**

Run: `cd frontend && npm run test:run -- src/import/ImportDialog.test.tsx`
Expected: PASS.

Run: `cd frontend && npm run test:run && npm run build`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src
git commit -m "feat: add ICS import experience"
```

---

### Task 9: Build the desktop calendar, filters, today panel, and editors

**Files:**
- Create: `frontend/src/dashboard/{DashboardPage,Sidebar,CalendarBoard,TodayPanel,ItemDetail}.tsx`
- Create: `frontend/src/todos/TodoEditor.tsx`
- Create: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/api/calendar.ts`
- Modify: `frontend/src/styles/app.css`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: all Task 6 APIs and `uploadCalendar` from Task 8.
- Produces: approved three-column desktop dashboard and responsive fallback.

- [ ] **Step 1: Write dashboard behavior tests**

```tsx
it('filters courses and preserves a completed imported item after refresh', async () => {
  render(<DashboardPage />);
  expect(await screen.findByText('3주차 퀴즈 제출')).toBeInTheDocument();
  await user.click(screen.getByLabelText('자료구조 강좌 숨기기'));
  expect(screen.queryByText('3주차 퀴즈 제출')).not.toBeInTheDocument();
  await user.click(screen.getByLabelText('운영체제 강의 완료'));
  expect(await screen.findByText('1 / 2 완료')).toBeInTheDocument();
});
```

Test month navigation, today navigation, selected date, `외 N개`, course color update, imported read-only source fields, note editing, todo create/edit/delete, completion rollback on API error, empty state, and session-expired draft preservation in `sessionStorage`.

- [ ] **Step 2: Run dashboard tests and confirm failure**

Run: `cd frontend && npm run test:run -- src/dashboard/DashboardPage.test.tsx`
Expected: FAIL because dashboard components do not exist.

- [ ] **Step 3: Implement the approved desktop composition**

Use FullCalendar day-grid month view in the center. Map `CalendarItemResponse` to FullCalendar events while retaining the item type and ID in `extendedProps`. Keep visible course IDs, selected date, and selected item in `DashboardPage`. Refetch the visible UTC range after import and update local items after state mutations; roll back optimistic changes on failure.

Render the left sidebar with calendar/all/completed views and course toggles, the center calendar with month/today controls, and the right panel with selected-date progress and items. Imported detail fields are disabled except note and completion. `TodoEditor` owns freely editable title, date/time or all-day date, note, completion, and deletion confirmation.

At widths below `900px`, stack the today panel above the calendar and collapse course filters into a drawer; do not add mobile-only navigation.

- [ ] **Step 4: Verify UI behavior, accessibility basics, and build**

Run: `cd frontend && npm run test:run -- src/dashboard/DashboardPage.test.tsx`
Expected: PASS.

Run: `cd frontend && npm run test:run && npm run build`
Expected: PASS with no TypeScript errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/src
git commit -m "feat: build Serinder calendar dashboard"
```

---

### Task 10: Prove the complete MVP flow and document local operation

**Files:**
- Create: `frontend/playwright.config.ts`
- Create: `frontend/e2e/serinder-flow.spec.ts`
- Create: `backend/src/test/resources/e2e-initial.ics`
- Create: `backend/src/test/resources/e2e-updated.ics`
- Create: `README.md`
- Modify: `.gitignore`

**Interfaces:**
- Consumes: complete backend and frontend from Tasks 1–9.
- Produces: reproducible local startup instructions and an automated browser proof of the success criteria.

- [ ] **Step 1: Write the failing end-to-end scenario**

```ts
test('signup, import, complete, add todo, and re-import without losing state', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('tab', { name: '회원가입' }).click();
  await page.getByLabel('이메일').fill(`student-${Date.now()}@example.com`);
  await page.getByLabel('비밀번호').fill('strong-pass-123');
  await page.getByLabel('비밀번호 확인').fill('strong-pass-123');
  await page.getByRole('button', { name: '가입하기' }).click();
  await page.getByLabel('ICS 파일').setInputFiles('../backend/src/test/resources/e2e-initial.ics');
  await page.getByRole('button', { name: '일정 가져오기' }).click();
  await page.getByText('3주차 퀴즈 제출').click();
  await page.getByLabel('완료').check();
  await page.getByLabel('개인 메모').fill('시험 전에 복습');
  await page.getByRole('button', { name: '저장' }).click();
  await page.getByRole('button', { name: '개인 할 일' }).click();
  await page.getByLabel('제목').fill('발표 자료 정리');
  await page.getByRole('button', { name: '추가' }).click();
  await page.getByRole('button', { name: '일정 가져오기' }).click();
  await page.getByLabel('ICS 파일').setInputFiles('../backend/src/test/resources/e2e-updated.ics');
  await page.getByRole('button', { name: '일정 가져오기' }).click();
  await expect(page.getByLabel('완료')).toBeChecked();
  await expect(page.getByLabel('개인 메모')).toHaveValue('시험 전에 복습');
});
```

- [ ] **Step 2: Run the scenario and confirm the missing Playwright configuration fails**

Run: `docker compose up -d db && cd backend && ./mvnw spring-boot:run`

In another terminal run: `cd frontend && npm run dev -- --host 127.0.0.1`

Then run: `cd frontend && npm run e2e`
Expected: FAIL because `playwright.config.ts` has not been configured with the local base URL and browser project.

- [ ] **Step 3: Complete end-to-end configuration and operations documentation**

Configure Playwright for Chromium with base URL `http://127.0.0.1:5173`, trace on first retry, screenshot only on failure, and one worker for the shared local database. Document prerequisites, environment variables, database startup, backend and frontend commands, test commands, the 5MB/5,000-event limits, session-cookie behavior, and explicit MVP exclusions in `README.md`. Add test artifacts, local database data, logs, and coverage output to `.gitignore`.

- [ ] **Step 4: Run the full verification matrix**

Run: `cd backend && ./mvnw clean verify`
Expected: PASS for unit, MVC, repository, Testcontainers, and migration tests.

Run: `cd frontend && npm run test:run && npm run build && npm run e2e`
Expected: PASS for component tests, TypeScript production build, and Chromium end-to-end flow.

Run: `git status --short`
Expected: only the intended Task 10 files are modified before commit.

- [ ] **Step 5: Commit**

```bash
git add .gitignore README.md backend/src/test frontend
git commit -m "test: verify complete Serinder MVP flow"
```

---

## Final Acceptance Checklist

- [ ] New users can sign up, log in, restore a session, log out, and receive JSON errors.
- [ ] CSRF blocks an untrusted state-changing request and normal React mutations succeed.
- [ ] A supplied eCampus ICS imports with correct UID, category, title, and Seoul display time.
- [ ] Re-import is idempotent and preserves completion, completion time, and note.
- [ ] Missing source events archive, reappearing events restore, and an empty file cannot archive everything.
- [ ] Imported source fields cannot be modified through UI or API.
- [ ] Personal todos support create, edit, delete, complete, date/time, all-day, and notes.
- [ ] User A cannot learn whether User B's resources exist.
- [ ] The three-column desktop layout matches the approved draft and the fallback works below 900px.
- [ ] Backend tests, frontend tests, production build, and Playwright flow all pass from documented commands.
