package com.serinder.calendarsubscription;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.when;

import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@SpringBootTest
class CalendarSubscriptionRefreshConcurrencyIntegrationTest {
    private static final PostgreSQLContainer<?> POSTGRES =
            new PostgreSQLContainer<>(DockerImageName.parse("pgvector/pgvector:pg17")
                    .asCompatibleSubstituteFor("postgres"));
    private static final URI OLD_URL = URI.create("https://old-calendar.example.test/feed.ics");
    private static final URI NEW_URL = URI.create("https://new-calendar.example.test/feed.ics");

    static {
        POSTGRES.start();
    }

    @DynamicPropertySource
    static void properties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
        registry.add("spring.datasource.username", POSTGRES::getUsername);
        registry.add("spring.datasource.password", POSTGRES::getPassword);
        registry.add(
                "serinder.calendar-subscription.encryption-key-base64",
                () -> "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=");
    }

    @Autowired CalendarSubscriptionService service;
    @Autowired CalendarSubscriptionRepository subscriptions;
    @Autowired CalendarSubscriptionUrlCipher cipher;
    @Autowired JdbcTemplate jdbc;

    @MockitoBean CalendarSubscriptionUrlValidator validator;
    @MockitoBean CalendarSubscriptionFetcher fetcher;

    private UUID userId;

    @BeforeEach
    void setUp() {
        jdbc.update("delete from users");
        userId = UUID.randomUUID();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update(
                """
                insert into users (id, email, password_hash, email_verified, created_at, updated_at)
                values (?, ?, ?, false, ?, ?)
                """,
                userId,
                "student@example.com",
                "hash",
                now,
                now);
        when(validator.validate(OLD_URL.toString())).thenReturn(OLD_URL);
        when(validator.validate(NEW_URL.toString())).thenReturn(NEW_URL);
    }

    @Test
    void staleRefreshCannotOverwriteCalendarConnectedWhileFetchWasInFlight() throws Exception {
        service.connect(userId, OLD_URL, calendar("Old schedule"));

        CountDownLatch oldFetchStarted = new CountDownLatch(1);
        CountDownLatch releaseOldFetch = new CountDownLatch(1);
        when(fetcher.fetch(OLD_URL)).thenAnswer(invocation -> {
            oldFetchStarted.countDown();
            if (!releaseOldFetch.await(5, TimeUnit.SECONDS)) {
                throw new AssertionError("Timed out waiting to release the old subscription fetch");
            }
            return calendar("Stale old schedule");
        });
        when(fetcher.fetch(NEW_URL)).thenReturn(calendar("Fresh new schedule"));

        CompletableFuture<CalendarSubscriptionResponse> refresh =
                CompletableFuture.supplyAsync(() -> service.refresh(userId));

        assertThat(oldFetchStarted.await(5, TimeUnit.SECONDS)).isTrue();
        service.connect(userId, NEW_URL, calendar("Fresh new schedule"));
        releaseOldFetch.countDown();
        CalendarSubscriptionResponse refreshResponse = refresh.get(5, TimeUnit.SECONDS);

        assertThat(refreshResponse.configured()).isTrue();
        assertThat(refreshResponse.processed()).isNull();
        assertThat(jdbc.queryForObject(
                        "select summary from imported_events where user_id = ? and source_uid = ?",
                        String.class,
                        userId,
                        "shared-event"))
                .isEqualTo("Fresh new schedule");
        CalendarSubscription current = subscriptions.findByUserId(userId).orElseThrow();
        assertThat(cipher.decrypt(current.getEncryptedUrl(), current.getEncryptionIv()))
                .isEqualTo(NEW_URL.toString());
    }

    private byte[] calendar(String summary) {
        return ("""
                BEGIN:VCALENDAR
                VERSION:2.0
                PRODID:-//Serinder//Subscription Race Test//EN
                BEGIN:VEVENT
                UID:shared-event
                SUMMARY:%s
                CATEGORIES:Algorithms
                DTSTART:20260720T010000Z
                DTEND:20260720T020000Z
                END:VEVENT
                END:VCALENDAR
                """.formatted(summary))
                .replace("\n", "\r\n")
                .getBytes(StandardCharsets.UTF_8);
    }
}
