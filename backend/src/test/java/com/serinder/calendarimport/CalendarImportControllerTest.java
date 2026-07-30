package com.serinder.calendarimport;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.serinder.event.EventRepository;
import java.nio.charset.StandardCharsets;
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
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@SpringBootTest
@AutoConfigureMockMvc
class CalendarImportControllerTest {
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

    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired EventRepository events;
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
    void authenticatedImportUsesCurrentUser() throws Exception {
        mvc.perform(multipart("/api/calendar-imports")
                        .file(file("calendar.ics", validCalendar("event-1", "Lecture")))
                        .with(user("student@example.com"))
                        .with(csrf()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.created").value(1));

        assertThat(events.findByUserIdAndSourceUid(userId, "event-1")).isPresent();
    }

    @Test
    void unauthenticatedImportReturnsJsonUnauthorized() throws Exception {
        mvc.perform(multipart("/api/calendar-imports")
                        .file(file("calendar.ics", validCalendar("event-1", "Lecture")))
                        .with(csrf()))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("UNAUTHORIZED"));
    }

    @Test
    void missingCsrfReturnsJsonForbidden() throws Exception {
        mvc.perform(multipart("/api/calendar-imports")
                        .file(file("calendar.ics", validCalendar("event-1", "Lecture")))
                        .with(user("student@example.com")))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value("CSRF_INVALID"));
    }

    @Test
    void invalidCalendarReturnsBadRequest() throws Exception {
        mvc.perform(multipart("/api/calendar-imports")
                        .file(file("broken.ics", "not a calendar"))
                        .with(user("student@example.com"))
                        .with(csrf()))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_ICS"));
    }

    @Test
    void oversizedCalendarReturnsPayloadTooLarge() throws Exception {
        MockMultipartFile oversized = new MockMultipartFile(
                "file", "large.ics", "text/calendar", new byte[(5 * 1024 * 1024) + 1]);

        mvc.perform(multipart("/api/calendar-imports")
                        .file(oversized)
                        .with(user("student@example.com"))
                        .with(csrf()))
                .andExpect(status().isPayloadTooLarge())
                .andExpect(jsonPath("$.code").value("IMPORT_TOO_LARGE"));
    }

    @Test
    void concurrentImportReturnsConflict() throws Exception {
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
            mvc.perform(multipart("/api/calendar-imports")
                            .file(file("calendar.ics", validCalendar("event-1", "Lecture")))
                            .with(user("student@example.com"))
                            .with(csrf()))
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.code").value("IMPORT_IN_PROGRESS"));
        } finally {
            release.countDown();
            holder.get(5, TimeUnit.SECONDS);
            executor.shutdownNow();
        }
    }

    @Test
    void unexpectedPersistenceFailureReturnsTracedServerError() throws Exception {
        mvc.perform(multipart("/api/calendar-imports")
                        .file(file("invalid.ics", validCalendar("event-1", "x".repeat(501))))
                        .with(user("student@example.com"))
                        .with(csrf()))
                .andExpect(status().isInternalServerError())
                .andExpect(jsonPath("$.code").value("IMPORT_FAILED"))
                .andExpect(jsonPath("$.traceId").isNotEmpty());

        assertThat(events.findByUserIdAndSourceUid(userId, "event-1")).isEmpty();
    }

    private MockMultipartFile file(String filename, String content) {
        return new MockMultipartFile(
                "file", filename, "text/calendar", content.getBytes(StandardCharsets.UTF_8));
    }

    private String validCalendar(String uid, String summary) {
        return ("""
                BEGIN:VCALENDAR
                VERSION:2.0
                PRODID:-//Serinder//Test//EN
                BEGIN:VEVENT
                UID:%s
                SUMMARY:%s
                CATEGORIES:Algorithms
                DTSTART:20260720T010000Z
                DTEND:20260720T020000Z
                END:VEVENT
                END:VCALENDAR
                """.formatted(uid, summary)).replace("\n", "\r\n");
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
