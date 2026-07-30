# eCampus 인증 및 ICS 동기화 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 사용자가 입력한 세종대학교 학번과 비밀번호를 한 번만 사용해 eCampus에 로그인하고, ICS를 메모리로 내려받아 기존 Serinder 일정에 중복 없이 반영한다.

**Architecture:** Java 21 `HttpClient`와 메모리 `CookieManager`로 포털·SSO 세션을 한 동기화 요청 동안만 유지한다. eCampus 내보내기 폼을 HTTP로 제출해 받은 ICS 바이트를 기존 `CalendarImportService`에 전달하며, 기존 ICS URL 구독과 동일 UID를 공유한다.

**Tech Stack:** Spring Boot 3.5.3, Java 21 `HttpClient`, Jsoup, ical4j, PostgreSQL, React 19, Vitest, JUnit 5, Testcontainers

## Global Constraints

- 학번, 비밀번호, `PO1_JSESSIONID`, `ssotoken`, `MoodleSession`, `sesskey`, ICS `authtoken`을 로그나 DB에 기록하지 않는다.
- 외부 자격증명과 쿠키 저장소는 동기화 요청 종료 시 성공·실패와 관계없이 폐기한다.
- ICS 원본 바이트와 내보내기 URL은 영구 저장하지 않는다.
- `SUMMARY`는 제목, `DTSTART`는 최초 배치일, `DTEND`는 마감일과 D-day로 사용한다.
- `Progress start`와 `Progress stop`을 특별하게 해석하지 않는다.
- eCampus/ICS URL에서 동일한 UID를 받은 경우 기존 `ImportedEvent.id`와 사용자 상태를 유지한다.
- 커밋 메시지는 한국어로 작성한다.
- 이 계획 문서와 설계 문서는 커밋하지 않는다.

---

### Task 1: eCampus 설정과 단기 HTTP 세션

**Files:**
- Modify: `backend/pom.xml`
- Modify: `backend/src/main/resources/application.yml`
- Create: `backend/src/main/java/com/serinder/ecampus/EcampusProperties.java`
- Create: `backend/src/main/java/com/serinder/ecampus/EcampusHttpSession.java`
- Create: `backend/src/test/java/com/serinder/ecampus/EcampusHttpSessionTest.java`

**Interfaces:**
- Produces: `EcampusProperties` with portal login, redirect, SSO, export, timeout URLs/settings.
- Produces: `EcampusHttpSession.send(HttpRequest, BodyHandler<T>)`, `hasCookie(String)`, and `close()`.

- [ ] **Step 1: Add the Jsoup dependency**

Add an explicit parser dependency to `backend/pom.xml`:

```xml
<dependency>
    <groupId>org.jsoup</groupId>
    <artifactId>jsoup</artifactId>
</dependency>
```

Run:

```bash
cd backend && ./mvnw -q -DskipTests compile
```

Expected: Maven resolves Jsoup using Spring Boot dependency management and compilation succeeds.

- [ ] **Step 2: Write failing cookie lifecycle tests**

Create tests that use a local JDK `HttpServer` and assert cookie retention and deletion:

```java
@Test
void keepsCookiesAcrossRequestsAndClearsThemOnClose() {
    try (EcampusHttpSession session = EcampusHttpSession.create(Duration.ofSeconds(2))) {
        session.send(get(serverUri("/issue-cookie")), BodyHandlers.discarding());
        assertThat(session.hasCookie("MoodleSession")).isTrue();
        session.send(get(serverUri("/require-cookie")), BodyHandlers.ofString());
    }
    assertThat(recordedCookieHeader.get()).contains("MoodleSession=test-session");
}
```

Also assert that redirects are followed, connect/request timeouts are bounded, and response bodies do not appear in exception messages.

- [ ] **Step 3: Run the focused test and verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusHttpSessionTest test
```

Expected: FAIL because `EcampusHttpSession` does not exist.

- [ ] **Step 4: Implement the focused session wrapper**

Implement an `AutoCloseable` wrapper whose cookie manager never escapes:

```java
final class EcampusHttpSession implements AutoCloseable {
    private final CookieManager cookies;
    private final HttpClient client;

    static EcampusHttpSession create(Duration timeout) {
        CookieManager cookies = new CookieManager(null, CookiePolicy.ACCEPT_ALL);
        HttpClient client = HttpClient.newBuilder()
                .cookieHandler(cookies)
                .connectTimeout(timeout)
                .followRedirects(HttpClient.Redirect.NORMAL)
                .build();
        return new EcampusHttpSession(cookies, client);
    }

    <T> HttpResponse<T> send(
            HttpRequest request, HttpResponse.BodyHandler<T> handler) {
        // Convert IOException/InterruptedException to a sanitized eCampus exception.
    }

    boolean hasCookie(String name) {
        return cookies.getCookieStore().getCookies().stream()
                .anyMatch(cookie -> cookie.getName().equals(name));
    }

    @Override
    public void close() {
        cookies.getCookieStore().removeAll();
    }
}
```

Do not expose cookie values or the `CookieManager`.

- [ ] **Step 5: Add configuration properties**

Create an immutable configuration record and enable it from a small package configuration class:

```java
@ConfigurationProperties("serinder.ecampus")
record EcampusProperties(
        URI portalLoginPageUrl,
        URI portalLoginActionUrl,
        String portalRedirectUrl,
        URI portalReferer,
        URI ssoUrl,
        URI exportUrl,
        Duration connectTimeout,
        Duration requestTimeout) {}
```

Add non-secret defaults for the confirmed public eCampus endpoints and environment overrides for portal values:

```yaml
serinder:
  ecampus:
    portal-login-page-url: ${ECAMPUS_PORTAL_LOGIN_PAGE_URL:https://portal.sejong.ac.kr/jsp/login/loginSSL.jsp}
    portal-login-action-url: ${ECAMPUS_PORTAL_LOGIN_ACTION_URL:https://portal.sejong.ac.kr/comm/member/user/ssoLoginProc.do}
    portal-redirect-url: ${ECAMPUS_PORTAL_REDIRECT_URL:portal.sejong.ac.kr/comm/member/user/ssoLoginProc.do}
    portal-referer: ${ECAMPUS_PORTAL_REFERER:https://portal.sejong.ac.kr/jsp/login/loginSSL.jsp}
    sso-url: https://ecampus.sejong.ac.kr/sso/sso.php
    export-url: https://ecampus.sejong.ac.kr/calendar/export.php
    connect-timeout: 10s
    request-timeout: 30s
```

During the later live verification, compare the portal form action and `rtUrl` with these defaults before sending credentials. If the current portal differs, change only these configuration defaults and their tests.

- [ ] **Step 6: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusHttpSessionTest test
```

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/pom.xml backend/src/main/resources/application.yml \
  backend/src/main/java/com/serinder/ecampus/EcampusProperties.java \
  backend/src/main/java/com/serinder/ecampus/EcampusHttpSession.java \
  backend/src/test/java/com/serinder/ecampus/EcampusHttpSessionTest.java
git commit -m "기능: eCampus 단기 HTTP 세션 기반 추가"
```

### Task 2: 포털 로그인과 eCampus SSO

**Files:**
- Create: `backend/src/main/java/com/serinder/ecampus/EcampusAuthenticationException.java`
- Create: `backend/src/main/java/com/serinder/ecampus/EcampusAuthenticator.java`
- Create: `backend/src/test/java/com/serinder/ecampus/EcampusAuthenticatorTest.java`
- Modify: `backend/src/main/java/com/serinder/common/GlobalExceptionHandler.java`

**Interfaces:**
- Consumes: `EcampusProperties`, `EcampusHttpSession`.
- Produces: `EcampusHttpSession EcampusAuthenticator.authenticate(String studentId, String password)`.
- Produces error codes: `ECAMPUS_INVALID_CREDENTIALS`, `ECAMPUS_PORTAL_LOGIN_FAILED`, `ECAMPUS_SSO_FAILED`.

- [ ] **Step 1: Write failing authentication contract tests**

Use a local HTTP server with the same redirect and cookie behavior:

```java
@Test
void authenticatesPortalThenCreatesMoodleSession() {
    EcampusHttpSession session = authenticator.authenticate("22010000", "secret-password");

    assertThat(session.hasCookie("PO1_JSESSIONID")).isTrue();
    assertThat(session.hasCookie("ssotoken")).isTrue();
    assertThat(session.hasCookie("MoodleSession")).isTrue();
    assertThat(portalForm.get()).containsEntry("id", "22010000")
            .containsEntry("rtUrl", properties.portalRedirectUrl());
}
```

Add tests for:

- portal 401/invalid-login page -> `ECAMPUS_INVALID_CREDENTIALS`
- missing `PO1_JSESSIONID` or `ssotoken` -> `ECAMPUS_PORTAL_LOGIN_FAILED`
- missing `MoodleSession` after `/sso/sso.php` -> `ECAMPUS_SSO_FAILED`
- exception messages never contain the student ID or password
- failed authentication closes and clears the session

- [ ] **Step 2: Verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusAuthenticatorTest test
```

Expected: FAIL because authenticator classes do not exist.

- [ ] **Step 3: Implement URL-encoded portal login**

Send the same form fields confirmed in the earlier investigation:

```java
String body = form(Map.of(
        "id", studentId,
        "password", password,
        "rtUrl", properties.portalRedirectUrl()));

HttpRequest request = HttpRequest.newBuilder(properties.portalLoginActionUrl())
        .timeout(properties.requestTimeout())
        .header("Content-Type", "application/x-www-form-urlencoded")
        .header("Referer", properties.portalReferer().toString())
        .POST(BodyPublishers.ofString(body, StandardCharsets.UTF_8))
        .build();
```

Validate authentication using cookie existence and final response location/content, never cookie values.

- [ ] **Step 4: Implement SSO exchange**

Use the same `EcampusHttpSession`:

```java
HttpRequest request = HttpRequest.newBuilder(properties.ssoUrl())
        .timeout(properties.requestTimeout())
        .header("Accept", "text/html,application/xhtml+xml")
        .GET()
        .build();
session.send(request, BodyHandlers.discarding());
if (!session.hasCookie("MoodleSession")) {
    throw new EcampusAuthenticationException("ECAMPUS_SSO_FAILED");
}
```

Return the session only after all three cookie names exist.

- [ ] **Step 5: Map sanitized API errors**

Add exception handlers:

```java
@ExceptionHandler(EcampusAuthenticationException.class)
ResponseEntity<ApiError> ecampusAuthentication(
        EcampusAuthenticationException exception, HttpServletRequest request) {
    HttpStatus status = exception.isInvalidCredentials()
            ? HttpStatus.UNAUTHORIZED
            : HttpStatus.BAD_GATEWAY;
    return ResponseEntity.status(status).body(error(
            exception.code(), "eCampus authentication failed", Map.of(), request));
}
```

- [ ] **Step 6: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusAuthenticatorTest test
```

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/src/main/java/com/serinder/ecampus \
  backend/src/test/java/com/serinder/ecampus/EcampusAuthenticatorTest.java \
  backend/src/main/java/com/serinder/common/GlobalExceptionHandler.java
git commit -m "기능: 세종 포털과 eCampus SSO 인증 구현"
```

### Task 3: 로그인 세션을 사용한 ICS 다운로드

**Files:**
- Create: `backend/src/main/java/com/serinder/ecampus/EcampusCalendarExportClient.java`
- Create: `backend/src/main/java/com/serinder/ecampus/EcampusCalendarExportException.java`
- Create: `backend/src/test/java/com/serinder/ecampus/EcampusCalendarExportClientTest.java`
- Create: `backend/src/test/resources/ecampus/calendar-export.html`
- Create: `backend/src/test/resources/ecampus/calendar-export.ics`

**Interfaces:**
- Consumes: authenticated `EcampusHttpSession`, `EcampusProperties`.
- Produces: `byte[] EcampusCalendarExportClient.download(EcampusHttpSession session)`.

- [ ] **Step 1: Create sanitized fixtures**

The HTML fixture must use the verified Moodle form field names and fake values:

```html
<form action="/calendar/export_execute.php" method="post">
  <input type="hidden" name="sesskey" value="fake-sesskey">
  <input type="hidden" name="_qf__core_calendar_export_form" value="1">
  <input type="radio" name="events[exportevents]" value="all">
  <input type="radio" name="period[timeperiod]" value="custom">
  <button type="submit" name="export" value="1">내보내기</button>
</form>
```

The ICS fixture must contain one event whose date roles are unambiguous:

```ics
BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Serinder//Test//EN
BEGIN:VEVENT
UID:fake-event-1@ecampus.example
SUMMARY:자료구조 과제 Progress stop
CATEGORIES:자료구조
DTSTART:20260910T090000Z
DTEND:20260915T145900Z
END:VEVENT
END:VCALENDAR
```

- [ ] **Step 2: Write failing export tests**

Assert that the client:

- GETs the export page first
- parses `sesskey` and `_qf__core_calendar_export_form`
- resolves and POSTs the form's actual `action` on the configured eCampus origin
- POSTs `events[exportevents]=all`
- POSTs `period[timeperiod]=custom`
- includes the `export` submit control
- accepts only a valid ICS response
- rejects a login redirect, missing form, response over 5 MB, or non-calendar body

Example:

```java
@Test
void submitsMoodleExportFormAndReturnsIcsBytes() {
    byte[] result = client.download(authenticatedSession);

    assertThat(new String(result, UTF_8)).contains("BEGIN:VCALENDAR");
    assertThat(submittedForm.get())
            .containsEntry("sesskey", "fake-sesskey")
            .containsEntry("events[exportevents]", "all")
            .containsEntry("period[timeperiod]", "custom");
}
```

- [ ] **Step 3: Verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusCalendarExportClientTest test
```

Expected: FAIL because the export client does not exist.

- [ ] **Step 4: Implement GET, form parsing, and POST**

Use Jsoup only for form structure:

```java
Document page = Jsoup.parse(exportPageHtml, properties.exportUrl().toString());
Element form = page.selectFirst("form:has(input[name=sesskey])");
URI submitUri = requireSameOriginFormAction(form, properties.exportUrl());
String sesskey = requireValue(form, "input[name=sesskey]");
String qf = requireValue(form, "input[name=_qf__core_calendar_export_form]");
```

Do not hardcode `export_execute.php`: resolve the form action from the current page and reject a missing, non-HTTP(S), or cross-origin action. Build the form with the confirmed values and read the body with the existing 5 MB bound. Validate that the body begins with a `VCALENDAR` after optional UTF-8 whitespace/BOM.

- [ ] **Step 5: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusCalendarExportClientTest test
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/main/java/com/serinder/ecampus/EcampusCalendarExportClient.java \
  backend/src/main/java/com/serinder/ecampus/EcampusCalendarExportException.java \
  backend/src/test/java/com/serinder/ecampus/EcampusCalendarExportClientTest.java \
  backend/src/test/resources/ecampus
git commit -m "기능: eCampus ICS 메모리 다운로드 추가"
```

### Task 4: 기존 ICS 가져오기와 보존 정책 연결

**Files:**
- Modify: `backend/src/main/java/com/serinder/calendarimport/model/ImportResult.java`
- Modify: `backend/src/main/java/com/serinder/calendarimport/CalendarImportService.java`
- Modify: `backend/src/main/java/com/serinder/calendarimport/CalendarImportTransactionService.java`
- Modify: `backend/src/main/java/com/serinder/calendarsubscription/CalendarSubscriptionService.java`
- Modify: `backend/src/test/java/com/serinder/calendarimport/CalendarImportServiceTest.java`
- Modify: `backend/src/test/java/com/serinder/calendarsubscription/CalendarSubscriptionControllerTest.java`
- Modify: `frontend/src/api/calendar.ts`

**Interfaces:**
- Produces: `MissingEventPolicy { ARCHIVE_MISSING, KEEP_MISSING }`.
- Produces: `ImportResult.processed()` for total valid events in the current response.
- Produces overload: `importCalendar(UUID, String, InputStream, MissingEventPolicy)`.

- [ ] **Step 1: Write failing preservation and count tests**

Add tests:

```java
@Test
void rollingEcampusSnapshotKeepsEventsOutsideCurrentWindow() {
    service.importCalendar(userId, "old.ics", stream(twoEvents()),
            MissingEventPolicy.KEEP_MISSING);

    ImportResult result = service.importCalendar(userId, "new.ics", stream(oneEvent()),
            MissingEventPolicy.KEEP_MISSING);

    assertThat(result.processed()).isEqualTo(1);
    assertThat(events.findByUserIdAndSourceUid(userId, "event-2")
            .orElseThrow().getSourceStatus()).isEqualTo(ACTIVE);
}
```

Keep the existing manual file snapshot test proving `ARCHIVE_MISSING` still archives absent events. Add a subscription test proving URL refresh uses `KEEP_MISSING`.

- [ ] **Step 2: Verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=CalendarImportServiceTest,CalendarSubscriptionControllerTest test
```

Expected: FAIL because policy and `processed` do not exist.

- [ ] **Step 3: Implement explicit missing-event policy**

Add:

```java
public enum MissingEventPolicy {
    ARCHIVE_MISSING,
    KEEP_MISSING
}
```

Only execute the archive loop when the policy is `ARCHIVE_MISSING`. File upload keeps the current snapshot behavior. ICS URL refresh and eCampus direct download use `KEEP_MISSING` because Moodle's export range rolls forward over time.

Return:

```java
return new ImportResult(
        snapshot.size(), created, updated, archived, restored,
        calendar.skipped().size(), calendar.skipped());
```

Update the frontend TypeScript interface with `processed: number`.

- [ ] **Step 4: Verify existing user state remains attached**

Extend the reimport test to assert that matching UID preserves:

- `ImportedEvent.id`
- `EventState.completed`
- `EventState.note`
- `CalendarItemPlacement.scheduledDate`
- date-specific ordering overrides

- [ ] **Step 5: Run focused and regression tests**

Run:

```bash
cd backend && ./mvnw -Dtest=CalendarImportServiceTest,CalendarSubscriptionControllerTest,CalendarApiIntegrationTest test
cd frontend && npm run test:run -- src/import/CalendarIntegrationDialog.test.tsx
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/main/java/com/serinder/calendarimport \
  backend/src/main/java/com/serinder/calendarsubscription/CalendarSubscriptionService.java \
  backend/src/test/java/com/serinder/calendarimport/CalendarImportServiceTest.java \
  backend/src/test/java/com/serinder/calendarsubscription/CalendarSubscriptionControllerTest.java \
  frontend/src/api/calendar.ts
git commit -m "수정: eCampus 일정의 UID와 과거 배치를 보존"
```

### Task 5: 일회성 동기화 API

**Files:**
- Create: `backend/src/main/java/com/serinder/ecampus/EcampusSyncRequest.java`
- Create: `backend/src/main/java/com/serinder/ecampus/EcampusSyncResponse.java`
- Create: `backend/src/main/java/com/serinder/ecampus/EcampusSyncService.java`
- Create: `backend/src/main/java/com/serinder/ecampus/EcampusSyncController.java`
- Create: `backend/src/test/java/com/serinder/ecampus/EcampusSyncServiceTest.java`
- Create: `backend/src/test/java/com/serinder/ecampus/EcampusSyncControllerTest.java`

**Interfaces:**
- Produces: `POST /api/ecampus/sync`.
- Produces response: `scheduleCount`, `documentCount`, `partial`.
- Plan 2 extends `documentCount`; Plan 1 returns zero.

- [ ] **Step 1: Write failing service lifecycle tests**

Mock only the focused collaborators:

```java
@Test
void downloadsImportsAndAlwaysClosesExternalSession() {
    when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
    when(exportClient.download(session)).thenReturn(icsBytes);
    when(imports.importCalendar(
            eq(userId), eq("ecampus.ics"), any(InputStream.class), eq(KEEP_MISSING)))
            .thenReturn(new ImportResult(12, 3, 0, 0, 0, 0, List.of()));

    EcampusSyncResponse response = service.sync(userId, "22010000", "pw");

    assertThat(response.scheduleCount()).isEqualTo(12);
    assertThat(response.documentCount()).isZero();
    verify(session).close();
}
```

Add a failure-path test proving `close()` runs when export or import throws.

- [ ] **Step 2: Write failing controller security tests**

Use MockMvc to assert:

- authenticated + CSRF -> 200
- missing CSRF -> 403
- unauthenticated -> 401
- blank/oversized student ID or password -> 400
- request/exception serialization never echoes password

Use a normal class rather than a Java record for the request so generated `toString()` cannot expose the password:

```java
public final class EcampusSyncRequest {
    @NotBlank @Size(max = 32)
    private String studentId;
    @NotBlank @Size(max = 256)
    private String password;
    // Jackson constructor/getters only; no password-bearing toString.
}
```

- [ ] **Step 3: Verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusSyncServiceTest,EcampusSyncControllerTest test
```

Expected: FAIL because sync API classes do not exist.

- [ ] **Step 4: Implement orchestration**

The service must use try-with-resources:

```java
public EcampusSyncResponse sync(
        UUID userId, String studentId, String password) {
    try (EcampusHttpSession session =
            authenticator.authenticate(studentId, password)) {
        byte[] ics = calendarExport.download(session);
        ImportResult imported = imports.importCalendar(
                userId,
                "ecampus.ics",
                new ByteArrayInputStream(ics),
                MissingEventPolicy.KEEP_MISSING);
        return new EcampusSyncResponse(imported.processed(), 0, false);
    }
}
```

Do not persist or return the student ID.

- [ ] **Step 5: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusSyncServiceTest,EcampusSyncControllerTest test
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/main/java/com/serinder/ecampus \
  backend/src/test/java/com/serinder/ecampus/EcampusSyncServiceTest.java \
  backend/src/test/java/com/serinder/ecampus/EcampusSyncControllerTest.java
git commit -m "기능: eCampus 일회성 일정 동기화 API 추가"
```

### Task 6: eCampus 동기화 UI

**Files:**
- Create: `frontend/src/api/ecampus.ts`
- Create: `frontend/src/import/EcampusSyncDialog.tsx`
- Create: `frontend/src/import/EcampusSyncDialog.test.tsx`
- Modify: `frontend/src/dashboard/Sidebar.tsx`
- Modify: `frontend/src/dashboard/Sidebar.test.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/styles/app.css`

**Interfaces:**
- Consumes: `POST /api/ecampus/sync`.
- Produces: sidebar `eCampus 동기화` launcher and credential dialog.

- [ ] **Step 1: Write failing dialog tests**

Cover:

```tsx
it('clears credentials whenever the dialog closes', async () => {
  const { rerender } = render(<EcampusSyncDialog open onClose={close} onSynced={synced} />);
  fireEvent.change(screen.getByLabelText('학번'), { target: { value: '22010000' } });
  fireEvent.change(screen.getByLabelText('비밀번호'), { target: { value: 'secret' } });
  fireEvent.click(screen.getByRole('button', { name: '닫기' }));
  rerender(<EcampusSyncDialog open onClose={close} onSynced={synced} />);
  expect(screen.getByLabelText('학번')).toHaveValue('');
  expect(screen.getByLabelText('비밀번호')).toHaveValue('');
});
```

Also test:

- submit calls API once and disables the button
- success copy is `동기화가 완료됐어요` with two counts
- partial copy is `일부 자료를 가져오지 못했어요`
- 401 copy is `학번과 비밀번호를 확인해 주세요.`
- closing/reopening and successful completion clear both fields
- Escape and focus trap match the existing integration dialog

- [ ] **Step 2: Verify failure**

Run:

```bash
cd frontend && npm run test:run -- src/import/EcampusSyncDialog.test.tsx
```

Expected: FAIL because the component does not exist.

- [ ] **Step 3: Add API types and client**

```ts
export interface EcampusSyncResult {
  scheduleCount: number;
  documentCount: number;
  partial: boolean;
}

export function syncEcampus(studentId: string, password: string) {
  return apiRequest<EcampusSyncResult>('/api/ecampus/sync', {
    method: 'POST',
    body: JSON.stringify({ studentId, password }),
  });
}
```

- [ ] **Step 4: Implement the minimal dialog**

Use password input type `password`, `autoComplete="off"`, local component state only, and no `sessionStorage`/`localStorage`.

On success show:

```tsx
<h3>{result.partial ? '일부 자료를 가져오지 못했어요' : '동기화가 완료됐어요'}</h3>
<p>일정 {result.scheduleCount}개 · 검색 자료 {result.documentCount}개</p>
```

- [ ] **Step 5: Add sidebar launcher and dashboard refresh**

Add a distinct footer action above `ICS 연동하기`:

```tsx
<button type="button" className="integration-launch" onClick={props.onOpenEcampusSync}>
  <span><strong>eCampus 동기화</strong><small>일정과 검색 자료 가져오기</small></span>
</button>
```

After success, keep the dialog open long enough to show the result summary, clear the calendar cache, and increment `dataRevision`. Clear credentials immediately; close only when the user chooses `닫기`.

- [ ] **Step 6: Run focused UI tests and build**

Run:

```bash
cd frontend && npm run test:run -- \
  src/import/EcampusSyncDialog.test.tsx \
  src/dashboard/Sidebar.test.tsx \
  src/dashboard/DashboardPage.test.tsx
npm run build
```

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/api/ecampus.ts frontend/src/import/EcampusSyncDialog.tsx \
  frontend/src/import/EcampusSyncDialog.test.tsx frontend/src/dashboard/Sidebar.tsx \
  frontend/src/dashboard/Sidebar.test.tsx frontend/src/dashboard/DashboardPage.tsx \
  frontend/src/dashboard/DashboardPage.test.tsx frontend/src/styles/app.css
git commit -m "기능: eCampus 일회성 동기화 화면 추가"
```

### Task 7: 실제 eCampus 계약 검증

**Files:**
- Modify only if the live contract differs:
  - `backend/src/main/resources/application.yml`
  - `backend/src/main/java/com/serinder/ecampus/EcampusAuthenticator.java`
  - `backend/src/main/java/com/serinder/ecampus/EcampusCalendarExportClient.java`
  - corresponding sanitized fixtures and tests

**Interfaces:**
- Verifies the production contract used by all earlier tasks.

- [ ] **Step 1: Start Serinder locally without credential logging**

Run:

```bash
cd backend && ./mvnw spring-boot:run
cd frontend && npm run dev
```

Before login, confirm application logging does not enable HTTP request bodies or Java HTTP wire logging.

- [ ] **Step 2: Let the user enter credentials directly**

Open the local Serinder eCampus dialog. The user, not Codex, enters the student ID and password.

- [ ] **Step 3: Inspect only non-secret contract details**

Confirm:

- portal form action and field names
- redirect status sequence
- existence, not values, of `PO1_JSESSIONID`, `ssotoken`, `MoodleSession`
- export form action and field names
- ICS response content type and `VCALENDAR` body

Do not copy cookies, `sesskey`, tokens, student ID, password, or actual course content into chat, logs, fixtures, or files.

- [ ] **Step 4: Update sanitized fixtures if necessary**

If a selector or form field differs, first update the fake fixture with fake values, make the focused test fail, then update production code until it passes.

- [ ] **Step 5: Verify security and end-to-end results**

Check:

- calendar displays the imported events on `DTSTART`
- detail/D-day uses `DTEND`
- re-running sync does not duplicate UIDs
- existing completed state, note, placement, and ordering survive
- DB has no external credentials, cookies, or ICS bytes
- logs contain none of those values

- [ ] **Step 6: Run full regression**

Run:

```bash
cd backend && ./mvnw test
cd frontend && npm run test:run && npm run build
```

Expected: all backend and frontend tests pass.

- [ ] **Step 7: Commit contract corrections only if files changed**

```bash
git add backend/src/main/resources/application.yml \
  backend/src/main/java/com/serinder/ecampus \
  backend/src/test/java/com/serinder/ecampus \
  backend/src/test/resources/ecampus
git commit -m "수정: 실제 eCampus 인증과 내보내기 계약 반영"
```
