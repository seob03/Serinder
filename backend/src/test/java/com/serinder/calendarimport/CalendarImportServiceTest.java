package com.serinder.calendarimport;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

import com.serinder.ai.AiTextGenerator;
import com.serinder.calendar.CalendarItemOrderOverride;
import com.serinder.calendar.CalendarItemResponse;
import com.serinder.calendar.CalendarItemService;
import com.serinder.calendarimport.model.ImportResult;
import com.serinder.event.EventRepository;
import com.serinder.event.EventState;
import com.serinder.event.EventStateRepository;
import com.serinder.event.ImportedEvent;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@SpringBootTest
class CalendarImportServiceTest {
    private static final PostgreSQLContainer<?> POSTGRES =
            new PostgreSQLContainer<>(DockerImageName.parse("pgvector/pgvector:pg17")
                    .asCompatibleSubstituteFor("postgres"));

    static {
        POSTGRES.start();
    }

    @DynamicPropertySource
    static void databaseProperties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
        registry.add("spring.datasource.username", POSTGRES::getUsername);
        registry.add("spring.datasource.password", POSTGRES::getPassword);
    }

    @Autowired CalendarImportService service;
    @Autowired EventRepository events;
    @Autowired EventStateRepository states;
    @Autowired ImportHistoryRepository histories;
    @Autowired CalendarItemService calendarItems;
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager transactionManager;
    @MockitoBean AiTextGenerator titleGenerator;

    private UUID userId;

    @BeforeEach
    void createUser() {
        jdbc.update("delete from users");
        userId = UUID.randomUUID();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into users (id, email, password_hash, email_verified, created_at, updated_at)
                values (?, ?, ?, false, ?, ?)
                """, userId, "student@example.com", "hash", now, now);
    }

    @Test
    void reimportUpdatesSourceButPreservesCompletion() {
        service.importCalendar(userId, file("initial.ics", calendar("Original title", "20260720T010000Z")));
        ImportedEvent first = events.findByUserIdAndSourceUid(userId, "event-1").orElseThrow();
        states.saveAndFlush(new EventState(
                UUID.randomUUID(), userId, first.getId(), true, Instant.now(), Instant.now()));
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into calendar_item_placements
                    (id, user_id, item_type, item_id, scheduled_date, folder_id,
                     display_order, user_modified, created_at, updated_at)
                values (?, ?, 'IMPORTED_EVENT', ?, ?, null, 4, true, ?, ?)
                """, UUID.randomUUID(), userId, first.getId(), LocalDate.of(2026, 7, 25), now, now);
        jdbc.update("""
                insert into calendar_item_order_overrides
                    (id, user_id, calendar_date, item_type, item_id, display_order, created_at, updated_at)
                values (?, ?, ?, 'IMPORTED_EVENT', ?, 7, ?, ?)
                """, UUID.randomUUID(), userId, LocalDate.of(2026, 7, 25), first.getId(), now, now);

        ImportResult result = service.importCalendar(
                userId, file("changed.ics", calendar("변경된 학교 제목", "20260721T020000Z")));

        ImportedEvent event = events.findByUserIdAndSourceUid(userId, "event-1").orElseThrow();
        EventState state = states.findByUserIdAndEventId(userId, event.getId()).orElseThrow();
        assertThat(result.updated()).isEqualTo(1);
        assertThat(event.getSummary()).isEqualTo("변경된 학교 제목");
        assertThat(state.isCompleted()).isTrue();
        assertThat(jdbc.queryForObject("""
                select scheduled_date from calendar_item_placements
                where user_id = ? and item_type = 'IMPORTED_EVENT' and item_id = ?
                """, LocalDate.class, userId, event.getId()))
                .isEqualTo(LocalDate.of(2026, 7, 25));
        assertThat(jdbc.queryForObject("""
                select display_order from calendar_item_order_overrides
                where user_id = ? and calendar_date = ?
                  and item_type = 'IMPORTED_EVENT' and item_id = ?
                """, Integer.class, userId, LocalDate.of(2026, 7, 25), event.getId()))
                .isEqualTo(7);
    }

    @Test
    void identicalReimportDoesNotCountAsUpdate() {
        MockMultipartFile snapshot = file("calendar.ics", calendar("Original title", "20260720T010000Z"));
        service.importCalendar(userId, snapshot);
        UUID originalId = events.findByUserIdAndSourceUid(userId, "event-1").orElseThrow().getId();

        ImportResult result = service.importCalendar(
                userId, file("calendar.ics", calendar("Original title", "20260720T010000Z")));

        assertThat(result.created()).isZero();
        assertThat(result.updated()).isZero();
        assertThat(result.archived()).isZero();
        assertThat(result.restored()).isZero();
        assertThat(events.findByUserIdAndSourceUid(userId, "event-1").orElseThrow().getId())
                .isEqualTo(originalId);
    }

    @Test
    void genericDeadlineUsesDescriptionDerivedTitle() {
        given(titleGenerator.generate(anyString(), anyString())).willReturn("""
                {"displayTitle":"프로토타입보고서 제출",\
                 "evidence":"프로토타입보고서를 제출하시기 바랍니다",\
                 "confidence":"high"}
                """);

        service.importCalendar(userId, file(
                "deadline.ics",
                calendarWithEvents(eventWithDescription(
                        "deadline-1",
                        "마감 기한",
                        "20261001T090000Z",
                        "프로토타입보고서를 제출하시기 바랍니다"))));

        ImportedEvent imported = events.findByUserIdAndSourceUid(userId, "deadline-1").orElseThrow();
        CalendarItemResponse item = calendarItems.item(
                userId, CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, imported.getId());

        assertThat(imported.getSummary()).isEqualTo("마감 기한");
        assertThat(item.title()).isEqualTo("프로토타입보고서 제출");
    }

    @Test
    void unchangedDeadlineReimportReusesExtractedTitle() {
        given(titleGenerator.generate(anyString(), anyString())).willReturn("""
                {"displayTitle":"프로토타입보고서 제출",\
                 "evidence":"프로토타입보고서를 제출하시기 바랍니다",\
                 "confidence":"high"}
                """);
        String calendar = calendarWithEvents(eventWithDescription(
                "deadline-1",
                "마감 기한",
                "20261001T090000Z",
                "프로토타입보고서를 제출하시기 바랍니다"));

        service.importCalendar(userId, file("first.ics", calendar));
        service.importCalendar(userId, file("second.ics", calendar));

        verify(titleGenerator, times(1)).generate(anyString(), anyString());
    }

    @Test
    void reimportMatchesDashboardCourseByCourseCodeWhenExternalIdsDiffer() {
        String category = "2026_20_009960_001_3210_U";
        String dashboardCourseName =
                "Capstone디자인(산학협력프로젝트) (009960-001) (2학기) "
                        + "009960-001 / 한동일 / 임태진";
        String snapshot = calendarWithEvents(eventWithCategory(
                "capstone-event", "캡스톤 일정", "20261001T090000Z", category));
        service.importCalendar(userId, file("before-course-mapping.ics", snapshot));
        ImportedEvent before = events.findByUserIdAndSourceUid(
                userId, "capstone-event").orElseThrow();
        UUID originalCourseId = before.getCourseId();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into ecampus_course_mappings
                    (id, user_id, external_course_id, course_name, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?)
                """, UUID.randomUUID(), userId, "32377", dashboardCourseName, now, now);

        service.importCalendar(userId, file("after-course-mapping.ics", snapshot));

        ImportedEvent after = events.findByUserIdAndSourceUid(
                userId, "capstone-event").orElseThrow();
        CalendarItemResponse item = calendarItems.item(
                userId, CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, after.getId());
        assertThat(after.getCourseId()).isEqualTo(originalCourseId);
        assertThat(item.courseName()).isEqualTo("Capstone디자인(산학협력프로젝트)");
        assertThat(jdbc.queryForObject("""
                select course_id from ecampus_course_mappings
                where user_id = ? and external_course_id = ?
                """, UUID.class, userId, "32377"))
                .isEqualTo(originalCourseId);
    }

    @Test
    void reimportDoesNotGuessWhenCategoryContainsMultipleMappedCourseCodes() {
        String category =
                "2026_20_008932_001_9005_U_2026_20_008932_002_9005_U";
        String snapshot = calendarWithEvents(eventWithCategory(
                "combined-course-event", "공통 일정", "20261001T090000Z", category));
        service.importCalendar(userId, file("before-ambiguous-mapping.ics", snapshot));
        UUID originalCourseId = events.findByUserIdAndSourceUid(
                userId, "combined-course-event").orElseThrow().getCourseId();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into ecampus_course_mappings
                    (id, user_id, external_course_id, course_name, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?)
                """, UUID.randomUUID(), userId, "34832",
                "Eastern Classics A (008932-001)", now, now);
        jdbc.update("""
                insert into ecampus_course_mappings
                    (id, user_id, external_course_id, course_name, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?)
                """, UUID.randomUUID(), userId, "34833",
                "Eastern Classics B (008932-002)", now, now);

        service.importCalendar(userId, file("after-ambiguous-mapping.ics", snapshot));

        ImportedEvent after = events.findByUserIdAndSourceUid(
                userId, "combined-course-event").orElseThrow();
        CalendarItemResponse item = calendarItems.item(
                userId, CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, after.getId());
        assertThat(after.getCourseId()).isEqualTo(originalCourseId);
        assertThat(item.courseName()).isEqualTo(category);
        assertThat(jdbc.queryForObject("""
                select count(*) from ecampus_course_mappings
                where user_id = ? and course_id is not null
                """, Integer.class, userId)).isZero();
    }

    @Test
    void reimportDoesNotPartiallyMatchLongerDashboardCourseCode() {
        String category = "2026_20_009960_001_3210_U";
        String snapshot = calendarWithEvents(eventWithCategory(
                "partial-code-event", "캡스톤 일정", "20261001T090000Z", category));
        service.importCalendar(userId, file("before-partial-mapping.ics", snapshot));
        UUID originalCourseId = events.findByUserIdAndSourceUid(
                userId, "partial-code-event").orElseThrow().getCourseId();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into ecampus_course_mappings
                    (id, user_id, external_course_id, course_name, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?)
                """, UUID.randomUUID(), userId, "32377",
                "다른 강좌 (1009960-0010)", now, now);

        service.importCalendar(userId, file("after-partial-mapping.ics", snapshot));

        ImportedEvent after = events.findByUserIdAndSourceUid(
                userId, "partial-code-event").orElseThrow();
        CalendarItemResponse item = calendarItems.item(
                userId, CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, after.getId());
        assertThat(after.getCourseId()).isEqualTo(originalCourseId);
        assertThat(item.courseName()).isEqualTo(category);
        assertThat(jdbc.queryForObject("""
                select course_id from ecampus_course_mappings
                where user_id = ? and external_course_id = ?
                """, UUID.class, userId, "32377")).isNull();
    }

    @Test
    void reimportKeepsLinkedCourseWhenDashboardNameAlreadyBelongsToAnotherCourse() {
        String category = "2026_20_009960_001_3210_U";
        String dashboardCourseName = "Capstone Design (009960-001)";
        String snapshot = calendarWithEvents(eventWithCategory(
                "name-collision-event", "캡스톤 일정", "20261001T090000Z", category));
        service.importCalendar(userId, file("before-name-collision.ics", snapshot));
        UUID originalCourseId = events.findByUserIdAndSourceUid(
                userId, "name-collision-event").orElseThrow().getCourseId();
        jdbc.update("update courses set color = '#ABCDEF' where id = ?", originalCourseId);
        UUID collidingCourseId = UUID.randomUUID();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into courses
                    (id, user_id, name, normalized_name, color, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?, ?)
                """, collidingCourseId, userId, dashboardCourseName,
                dashboardCourseName.toLowerCase(), "#FEDCBA", now, now);
        jdbc.update("""
                insert into ecampus_course_mappings
                    (id, user_id, external_course_id, course_name, course_id, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?, ?)
                """, UUID.randomUUID(), userId, "32377", dashboardCourseName,
                originalCourseId, now, now);

        service.importCalendar(userId, file("after-name-collision.ics", snapshot));

        ImportedEvent after = events.findByUserIdAndSourceUid(
                userId, "name-collision-event").orElseThrow();
        assertThat(after.getCourseId()).isEqualTo(originalCourseId);
        assertThat(jdbc.queryForObject(
                "select color from courses where id = ?", String.class, originalCourseId))
                .isEqualTo("#ABCDEF");
        assertThat(jdbc.queryForObject("""
                select course_id from ecampus_course_mappings
                where user_id = ? and external_course_id = ?
                """, UUID.class, userId, "32377"))
                .isEqualTo(originalCourseId);
    }

    @Test
    void reimportReusesCourseAssignedEarlierInSameSnapshot() {
        String firstCategory = "2026_20_009960_001_3210_U";
        String secondCategory = "2026_20_009960_001_9999_U";
        String snapshot = calendarWithEvents(
                eventWithCategory(
                        "same-course-first", "첫 일정", "20261001T090000Z", firstCategory),
                eventWithCategory(
                        "same-course-second", "둘째 일정", "20261002T090000Z", secondCategory));
        service.importCalendar(userId, file("before-shared-mapping.ics", snapshot));
        UUID firstCourseId = events.findByUserIdAndSourceUid(
                userId, "same-course-first").orElseThrow().getCourseId();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into ecampus_course_mappings
                    (id, user_id, external_course_id, course_name, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?)
                """, UUID.randomUUID(), userId, "32377",
                "Capstone Design (009960-001)", now, now);

        service.importCalendar(userId, file("after-shared-mapping.ics", snapshot));

        assertThat(events.findByUserIdAndSourceUid(
                userId, "same-course-first").orElseThrow().getCourseId())
                .isEqualTo(firstCourseId);
        assertThat(events.findByUserIdAndSourceUid(
                userId, "same-course-second").orElseThrow().getCourseId())
                .isEqualTo(firstCourseId);
        assertThat(jdbc.queryForObject("""
                select course_id from ecampus_course_mappings
                where user_id = ? and external_course_id = ?
                """, UUID.class, userId, "32377"))
                .isEqualTo(firstCourseId);
    }

    @Test
    void reimportKeepsCourseIdentityWhenDashboardNameChangesAgain() {
        String category = "2026_20_009960_001_3210_U";
        String snapshot = calendarWithEvents(eventWithCategory(
                "capstone-deadline", "마감 기한", "20261001T090000Z", category));
        service.importCalendar(userId, file("before-course-name.ics", snapshot));
        ImportedEvent before = events.findByUserIdAndSourceUid(
                userId, "capstone-deadline").orElseThrow();
        UUID originalCourseId = before.getCourseId();
        jdbc.update("update courses set color = '#ABCDEF' where id = ?", originalCourseId);
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into ecampus_course_mappings
                    (id, user_id, external_course_id, course_name, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?)
                """, UUID.randomUUID(), userId, "3210",
                "Capstone디자인(산학협력프로젝트)", now, now);

        service.importCalendar(userId, file("after-course-name.ics", snapshot));

        jdbc.update("""
                update ecampus_course_mappings
                set course_name = ?, updated_at = ?
                where user_id = ? and external_course_id = ?
                """, "캡스톤디자인 프로젝트", now.plusMinutes(1), userId, "3210");
        String renamedSnapshot = calendarWithEvents(
                eventWithCategory(
                        "new-capstone-event", "새 일정", "20261002T090000Z", category),
                eventWithCategory(
                        "capstone-deadline", "마감 기한", "20261001T090000Z", category));
        service.importCalendar(userId, file("renamed-course.ics", renamedSnapshot));

        ImportedEvent after = events.findByUserIdAndSourceUid(
                userId, "capstone-deadline").orElseThrow();
        ImportedEvent newlyImported = events.findByUserIdAndSourceUid(
                userId, "new-capstone-event").orElseThrow();
        CalendarItemResponse item = calendarItems.item(
                userId, CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, after.getId());
        assertThat(after.getCourseId()).isEqualTo(originalCourseId);
        assertThat(newlyImported.getCourseId()).isEqualTo(originalCourseId);
        assertThat(item.courseName()).isEqualTo("캡스톤디자인 프로젝트");
        assertThat(jdbc.queryForObject(
                "select color from courses where id = ?", String.class, originalCourseId))
                .isEqualTo("#ABCDEF");
        assertThat(jdbc.queryForObject("""
                select course_id from ecampus_course_mappings
                where user_id = ? and external_course_id = ?
                """, UUID.class, userId, "3210"))
                .isEqualTo(originalCourseId);
    }

    @Test
    void disappearanceArchivesAndReappearanceRestoresSameEvent() {
        service.importCalendar(userId, file("two.ics", calendarWithEvents(
                event("event-1", "First", "20260720T010000Z"),
                event("event-2", "Second", "20260722T010000Z"))));
        UUID secondId = events.findByUserIdAndSourceUid(userId, "event-2").orElseThrow().getId();

        ImportResult archived = service.importCalendar(userId, file("one.ics", calendarWithEvents(
                event("event-1", "First", "20260720T010000Z"))));
        assertThat(archived.archived()).isEqualTo(1);
        assertThat(events.findByUserIdAndSourceUid(userId, "event-2").orElseThrow().getSourceStatus())
                .isEqualTo(ImportedEvent.SourceStatus.ARCHIVED);

        ImportResult restored = service.importCalendar(userId, file("two-again.ics", calendarWithEvents(
                event("event-1", "First", "20260720T010000Z"),
                event("event-2", "Second", "20260722T010000Z"))));
        ImportedEvent second = events.findByUserIdAndSourceUid(userId, "event-2").orElseThrow();
        assertThat(restored.restored()).isEqualTo(1);
        assertThat(second.getId()).isEqualTo(secondId);
        assertThat(second.getSourceStatus()).isEqualTo(ImportedEvent.SourceStatus.ACTIVE);
    }

    @Test
    void rollingEcampusSnapshotKeepsEventsOutsideCurrentWindow() {
        service.importCalendar(
                userId,
                "old.ics",
                stream(calendarWithEvents(
                        event("event-1", "First", "20260720T010000Z"),
                        event("event-2", "Second", "20260722T010000Z"))),
                MissingEventPolicy.KEEP_MISSING);

        ImportResult result = service.importCalendar(
                userId,
                "new.ics",
                stream(calendarWithEvents(
                        event("event-1", "First", "20260720T010000Z"))),
                MissingEventPolicy.KEEP_MISSING);

        assertThat(result.processed()).isEqualTo(1);
        assertThat(result.archived()).isZero();
        assertThat(events.findByUserIdAndSourceUid(userId, "event-2")
                        .orElseThrow()
                        .getSourceStatus())
                .isEqualTo(ImportedEvent.SourceStatus.ACTIVE);
    }

    @Test
    void emptyCalendarIsRejectedWithoutArchivingExistingEvents() {
        service.importCalendar(userId, file("initial.ics", calendar("Original title", "20260720T010000Z")));

        assertThatThrownBy(() -> service.importCalendar(userId, file("empty.ics", calendarWithEvents())))
                .isInstanceOf(InvalidCalendarException.class)
                .hasMessage("EMPTY_CALENDAR");

        assertThat(events.findByUserIdAndSourceUid(userId, "event-1").orElseThrow().getSourceStatus())
                .isEqualTo(ImportedEvent.SourceStatus.ACTIVE);
        assertThat(histories.findAllByUserIdOrderByImportedAtDesc(userId).get(0).getStatus())
                .isEqualTo(ImportHistory.Status.FAILED);
        assertThat(histories.findAllByUserIdOrderByImportedAtDesc(userId).get(0).getErrorSummary())
                .isEqualTo("EMPTY_CALENDAR");
    }

    @Test
    void skippedItemsAreReportedAlongsideImportedEvents() {
        String missingUid = """
                BEGIN:VEVENT
                SUMMARY:Missing UID
                DTSTART:20260723T010000Z
                END:VEVENT
                """;

        ImportResult result = service.importCalendar(userId, file("mixed.ics", calendarWithEvents(
                event("event-1", "First", "20260720T010000Z"), missingUid)));

        assertThat(result.created()).isEqualTo(1);
        assertThat(result.processed()).isEqualTo(1);
        assertThat(result.skipped()).isEqualTo(1);
        assertThat(result.skippedEvents()).singleElement()
                .satisfies(skipped -> assertThat(skipped.reason()).isEqualTo("UID_MISSING"));
    }

    @Test
    void persistenceFailureRollsBackSnapshotAndRecordsFailedHistory() {
        service.importCalendar(userId, file("initial.ics", calendar("Original title", "20260720T010000Z")));
        String oversizedSummary = "x".repeat(501);

        assertThatThrownBy(() -> service.importCalendar(userId, file("invalid.ics", calendarWithEvents(
                event("event-1", "Changed before rollback", "20260721T010000Z"),
                event("event-2", oversizedSummary, "20260722T010000Z")))))
                .isInstanceOf(RuntimeException.class);

        assertThat(events.findByUserIdAndSourceUid(userId, "event-1").orElseThrow().getSummary())
                .isEqualTo("Original title");
        assertThat(events.findByUserIdAndSourceUid(userId, "event-2")).isEmpty();
        ImportHistory latest = histories.findAllByUserIdOrderByImportedAtDesc(userId).get(0);
        assertThat(latest.getStatus()).isEqualTo(ImportHistory.Status.FAILED);
        assertThat(latest.getErrorSummary()).isEqualTo("IMPORT_FAILED");
    }

    @Test
    void simultaneousImportForSameUserReturnsConflictException() throws Exception {
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        ExecutorService executor = Executors.newSingleThreadExecutor();
        Future<?> holder = executor.submit(() -> new TransactionTemplate(transactionManager).executeWithoutResult(status -> {
            jdbc.queryForObject(
                    "select pg_advisory_xact_lock(hashtextextended(?, 0))",
                    String.class,
                    userId.toString());
            locked.countDown();
            await(release);
        }));
        assertThat(locked.await(5, TimeUnit.SECONDS)).isTrue();

        try {
            assertThatThrownBy(() -> service.importCalendar(
                    userId, file("calendar.ics", calendar("Original title", "20260720T010000Z"))))
                    .isInstanceOf(ConcurrentImportException.class);
        } finally {
            release.countDown();
            holder.get(5, TimeUnit.SECONDS);
            executor.shutdownNow();
        }
    }

    @Test
    void uploadStreamReadFailureIsSanitizedAndRecordsFailedHistory() {
        MockMultipartFile unreadable = new MockMultipartFile(
                "file", "calendar.ics", "text/calendar", new byte[] {1}) {
            @Override
            public InputStream getInputStream() throws IOException {
                throw new IOException("temporary upload storage unavailable");
            }
        };

        assertThatThrownBy(() -> service.importCalendar(userId, unreadable))
                .isInstanceOf(CalendarImportFailedException.class)
                .hasMessage("IMPORT_FAILED");

        ImportHistory latest = histories.findAllByUserIdOrderByImportedAtDesc(userId).get(0);
        assertThat(latest.getStatus()).isEqualTo(ImportHistory.Status.FAILED);
        assertThat(latest.getErrorSummary()).isEqualTo("READ_FAILED");
    }

    @Test
    void historyStartFailureIsConvertedToSanitizedImportFailure() {
        UUID missingUserId = UUID.randomUUID();

        assertThatThrownBy(() -> service.importCalendar(
                missingUserId, file("calendar.ics", calendar("Original title", "20260720T010000Z"))))
                .isInstanceOf(CalendarImportFailedException.class)
                .hasMessage("IMPORT_FAILED");

        assertThat(histories.findAllByUserIdOrderByImportedAtDesc(missingUserId)).isEmpty();
    }

    private MockMultipartFile file(String filename, String content) {
        return new MockMultipartFile(
                "file", filename, "text/calendar", content.getBytes(StandardCharsets.UTF_8));
    }

    private InputStream stream(String content) {
        return new java.io.ByteArrayInputStream(content.getBytes(StandardCharsets.UTF_8));
    }

    private String calendar(String summary, String start) {
        return calendarWithEvents(event("event-1", summary, start));
    }

    private String calendarWithEvents(String... events) {
        String content = "BEGIN:VCALENDAR\n"
                + "VERSION:2.0\n"
                + "PRODID:-//Serinder//Test//EN\n"
                + String.join("", events)
                + "END:VCALENDAR\n";
        return content.replace("\n", "\r\n");
    }

    private String event(String uid, String summary, String start) {
        return """
                BEGIN:VEVENT
                UID:%s
                SUMMARY:%s
                CATEGORIES:Algorithms
                DTSTART:%s
                DTEND:20260721T030000Z
                END:VEVENT
                """.formatted(uid, summary, start);
    }

    private String eventWithDescription(
            String uid, String summary, String start, String description) {
        return """
                BEGIN:VEVENT
                UID:%s
                SUMMARY:%s
                DESCRIPTION:%s
                CATEGORIES:Algorithms
                DTSTART:%s
                DTEND:20261001T090000Z
                LAST-MODIFIED:20260925T000000Z
                END:VEVENT
                """.formatted(uid, summary, description, start);
    }

    private String eventWithCategory(
            String uid, String summary, String start, String category) {
        return """
                BEGIN:VEVENT
                UID:%s
                SUMMARY:%s
                CATEGORIES:%s
                DTSTART:%s
                DTEND:20261001T090000Z
                LAST-MODIFIED:20260925T000000Z
                END:VEVENT
                """.formatted(uid, summary, category, start);
    }

    private void await(CountDownLatch latch) {
        try {
            if (!latch.await(5, TimeUnit.SECONDS)) {
                throw new IllegalStateException("Timed out waiting for test synchronization");
            }
        } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Interrupted while waiting for test synchronization", exception);
        }
    }
}
