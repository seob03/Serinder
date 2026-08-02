package com.serinder.calendarsubscription;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;

import com.serinder.calendarimport.ImportHistory;
import com.serinder.calendarimport.ImportHistoryRepository;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.UUID;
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
class CalendarSubscriptionConnectionIntegrationTest {
    private static final PostgreSQLContainer<?> POSTGRES =
            new PostgreSQLContainer<>(DockerImageName.parse("pgvector/pgvector:pg17")
                    .asCompatibleSubstituteFor("postgres"));
    private static final URI SUBSCRIPTION_URL = URI.create("https://calendar.example.test/feed.ics");

    static {
        POSTGRES.start();
    }

    @DynamicPropertySource
    static void properties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
        registry.add("spring.datasource.username", POSTGRES::getUsername);
        registry.add("spring.datasource.password", POSTGRES::getPassword);
        registry.add("serinder.calendar-subscription.encryption-key-base64",
                () -> "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=");
    }

    @Autowired CalendarSubscriptionService service;
    @Autowired ImportHistoryRepository histories;
    @Autowired JdbcTemplate jdbc;

    @MockitoBean CalendarSubscriptionUrlValidator validator;
    @MockitoBean CalendarSubscriptionUrlCipher cipher;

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
        when(validator.validate(SUBSCRIPTION_URL.toString())).thenReturn(SUBSCRIPTION_URL);
    }

    @Test
    void rollsBackImportedEventsSubscriptionAndSuccessfulHistoryWhenEncryptionFails() {
        when(cipher.encrypt(anyString())).thenThrow(new IllegalStateException("encryption failed"));

        assertThatThrownBy(() -> service.connect(userId, SUBSCRIPTION_URL, calendar()))
                .isInstanceOf(IllegalStateException.class)
                .hasMessage("encryption failed");

        assertThat(jdbc.queryForObject(
                "select count(*) from imported_events where user_id = ?", Integer.class, userId)).isZero();
        assertThat(jdbc.queryForObject(
                "select count(*) from calendar_subscriptions where user_id = ?", Integer.class, userId)).isZero();
        assertThat(histories.findAllByUserIdOrderByImportedAtDesc(userId))
                .singleElement()
                .extracting(ImportHistory::getStatus)
                .isEqualTo(ImportHistory.Status.FAILED);
    }

    private byte[] calendar() {
        return """
                BEGIN:VCALENDAR
                VERSION:2.0
                PRODID:-//Serinder//Subscription Test//EN
                BEGIN:VEVENT
                UID:event-1
                SUMMARY:Imported before encryption failure
                CATEGORIES:Algorithms
                DTSTART:20260720T010000Z
                DTEND:20260720T020000Z
                END:VEVENT
                END:VCALENDAR
                """.replace("\n", "\r\n").getBytes(StandardCharsets.UTF_8);
    }
}
