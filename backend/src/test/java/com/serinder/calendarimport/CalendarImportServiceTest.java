package com.serinder.calendarimport;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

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
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager transactionManager;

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
    void reimportUpdatesSourceButPreservesCompletionAndNote() {
        service.importCalendar(userId, file("initial.ics", calendar("Original title", "20260720T010000Z")));
        ImportedEvent first = events.findByUserIdAndSourceUid(userId, "event-1").orElseThrow();
        states.saveAndFlush(new EventState(
                UUID.randomUUID(), userId, first.getId(), true, Instant.now(), "시험 전에 복습", Instant.now()));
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
        assertThat(state.getNote()).isEqualTo("시험 전에 복습");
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
        assertThat(histories.findAllByUserIdOrderByImportedAtDesc(userId).getFirst().getStatus())
                .isEqualTo(ImportHistory.Status.FAILED);
        assertThat(histories.findAllByUserIdOrderByImportedAtDesc(userId).getFirst().getErrorSummary())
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
        ImportHistory latest = histories.findAllByUserIdOrderByImportedAtDesc(userId).getFirst();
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

        ImportHistory latest = histories.findAllByUserIdOrderByImportedAtDesc(userId).getFirst();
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
