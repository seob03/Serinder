package com.serinder.calendarsubscription;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;
import static org.springframework.http.MediaType.APPLICATION_JSON;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.serinder.event.EventRepository;
import com.serinder.event.EventState;
import com.serinder.event.EventStateRepository;
import com.serinder.event.ImportedEvent;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@SpringBootTest
@AutoConfigureMockMvc
class CalendarSubscriptionControllerTest {
    private static final PostgreSQLContainer<?> POSTGRES =
            new PostgreSQLContainer<>(DockerImageName.parse("pgvector/pgvector:pg17")
                    .asCompatibleSubstituteFor("postgres"));
    private static final String URL = "https://8.8.8.8/ecampus/calendar.ics?auth=super-secret-token";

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
        registry.add("serinder.calendar-subscription.refresh-interval-ms", () -> "3600000");
    }

    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired EventRepository events;
    @Autowired EventStateRepository states;

    @MockitoBean CalendarSubscriptionFetcher fetcher;

    private UUID userId;

    @BeforeEach
    void createUser() {
        jdbc.update("delete from users");
        userId = insertUser("student@example.com");
    }

    @Test
    void savesUrlEncryptedAndReturnsOnlyMaskedState() throws Exception {
        String response = mvc.perform(put("/api/calendar-subscriptions")
                        .with(user("student@example.com"))
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"url\":\"" + URL + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.configured").value(true))
                .andExpect(jsonPath("$.maskedUrl").value("https://••••••"))
                .andExpect(jsonPath("$.active").value(true))
                .andExpect(jsonPath("$.lastRefreshedAt").doesNotExist())
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);

        byte[] encrypted = jdbc.queryForObject(
                "select encrypted_url from calendar_subscriptions where user_id = ?", byte[].class, userId);
        byte[] iv = jdbc.queryForObject(
                "select encryption_iv from calendar_subscriptions where user_id = ?", byte[].class, userId);
        assertThat(encrypted).isNotEqualTo(URL.getBytes(StandardCharsets.UTF_8));
        assertThat(new String(encrypted, StandardCharsets.ISO_8859_1)).doesNotContain("super-secret-token");
        assertThat(iv).hasSize(12);
        assertThat(response).doesNotContain("super-secret-token").doesNotContain("8.8.8.8");

        mvc.perform(get("/api/calendar-subscriptions").with(user("student@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.configured").value(true))
                .andExpect(jsonPath("$.maskedUrl").value("https://••••••"));
    }

    @Test
    void refreshMergesSourceChangesWithoutReplacingUserState() throws Exception {
        saveSubscription("student@example.com", URL);
        when(fetcher.fetch(any(URI.class)))
                .thenReturn(calendar("event-1", "Original title", "20260720T010000Z"))
                .thenReturn(calendar("event-1", "Changed title", "20260721T010000Z"));

        mvc.perform(post("/api/calendar-subscriptions/refresh")
                        .with(user("student@example.com")).with(csrf()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.created").value(1))
                .andExpect(jsonPath("$.updated").value(0));

        ImportedEvent original = events.findByUserIdAndSourceUid(userId, "event-1").orElseThrow();
        states.saveAndFlush(new EventState(
                UUID.randomUUID(), userId, original.getId(), true, Instant.now(), "keep this note", Instant.now()));
        jdbc.update("update event_states set important = true, display_order = 7 where user_id = ? and event_id = ?",
                userId, original.getId());

        mvc.perform(post("/api/calendar-subscriptions/refresh")
                        .with(user("student@example.com")).with(csrf()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.configured").value(true))
                .andExpect(jsonPath("$.updated").value(1))
                .andExpect(jsonPath("$.lastRefreshedAt").isNotEmpty())
                .andExpect(jsonPath("$.lastError").doesNotExist());

        ImportedEvent changed = events.findByUserIdAndSourceUid(userId, "event-1").orElseThrow();
        EventState state = states.findByUserIdAndEventId(userId, changed.getId()).orElseThrow();
        assertThat(changed.getId()).isEqualTo(original.getId());
        assertThat(changed.getSummary()).isEqualTo("Changed title");
        assertThat(state.isCompleted()).isTrue();
        assertThat(state.getNote()).isEqualTo("keep this note");
        assertThat(jdbc.queryForObject(
                "select important from event_states where user_id = ? and event_id = ?",
                Boolean.class, userId, changed.getId())).isTrue();
        assertThat(jdbc.queryForObject(
                "select display_order from event_states where user_id = ? and event_id = ?",
                Integer.class, userId, changed.getId())).isEqualTo(7);
    }

    @Test
    void refreshKeepsEventsMissingFromTheCurrentRollingWindow() throws Exception {
        saveSubscription("student@example.com", URL);
        when(fetcher.fetch(any(URI.class)))
                .thenReturn(calendarWithEvents(
                        event("event-1", "First", "20260720T010000Z"),
                        event("event-2", "Second", "20260722T010000Z")))
                .thenReturn(calendarWithEvents(
                        event("event-1", "First", "20260720T010000Z")));

        mvc.perform(post("/api/calendar-subscriptions/refresh")
                        .with(user("student@example.com")).with(csrf()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.processed").value(2));

        mvc.perform(post("/api/calendar-subscriptions/refresh")
                        .with(user("student@example.com")).with(csrf()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.processed").value(1))
                .andExpect(jsonPath("$.archived").value(0));

        assertThat(events.findByUserIdAndSourceUid(userId, "event-2")
                        .orElseThrow()
                        .getSourceStatus())
                .isEqualTo(ImportedEvent.SourceStatus.ACTIVE);
    }

    @Test
    void failedRefreshRecordsSanitizedErrorAndPreservesCalendar() throws Exception {
        saveSubscription("student@example.com", URL);
        when(fetcher.fetch(any(URI.class)))
                .thenReturn(calendar("event-1", "Existing title", "20260720T010000Z"))
                .thenThrow(new CalendarSubscriptionFetchException("FETCH_FAILED"));

        mvc.perform(post("/api/calendar-subscriptions/refresh")
                        .with(user("student@example.com")).with(csrf()))
                .andExpect(status().isOk());
        Instant successfulRefresh = jdbc.queryForObject(
                "select last_refreshed_at from calendar_subscriptions where user_id = ?", Instant.class, userId);

        mvc.perform(post("/api/calendar-subscriptions/refresh")
                        .with(user("student@example.com")).with(csrf()))
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.code").value("CALENDAR_REFRESH_FAILED"));

        assertThat(events.findByUserIdAndSourceUid(userId, "event-1")).isPresent();
        mvc.perform(get("/api/calendar-subscriptions").with(user("student@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.lastRefreshedAt").value(successfulRefresh.toString()))
                .andExpect(jsonPath("$.lastError").value("FETCH_FAILED"))
                .andExpect(jsonPath("$.lastErrorAt").isNotEmpty())
                .andExpect(content().string(org.hamcrest.Matchers.not(
                        org.hamcrest.Matchers.containsString("super-secret-token"))));
    }

    @Test
    void rejectsNonHttpsAndPrivateUrls() throws Exception {
        mvc.perform(put("/api/calendar-subscriptions")
                        .with(user("student@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"url\":\"http://calendar.example.com/feed.ics\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("CALENDAR_SUBSCRIPTION_URL_INVALID"));

        mvc.perform(put("/api/calendar-subscriptions")
                        .with(user("student@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"url\":\"https://127.0.0.1/feed.ics\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("CALENDAR_SUBSCRIPTION_URL_UNSAFE"));

        assertThat(jdbc.queryForObject("select count(*) from calendar_subscriptions", Integer.class)).isZero();
    }

    @Test
    void endpointsRequireAuthenticationAndCsrfAndIsolateUsers() throws Exception {
        mvc.perform(get("/api/calendar-subscriptions"))
                .andExpect(status().isUnauthorized());
        mvc.perform(put("/api/calendar-subscriptions")
                        .with(user("student@example.com"))
                        .contentType(APPLICATION_JSON).content("{\"url\":\"" + URL + "\"}"))
                .andExpect(status().isForbidden());

        saveSubscription("student@example.com", URL);
        insertUser("other@example.com");
        mvc.perform(get("/api/calendar-subscriptions").with(user("other@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.configured").value(false))
                .andExpect(jsonPath("$.maskedUrl").doesNotExist());
    }

    @Test
    void deleteRemovesOnlyCurrentUsersSubscription() throws Exception {
        saveSubscription("student@example.com", URL);

        mvc.perform(delete("/api/calendar-subscriptions")
                        .with(user("student@example.com")).with(csrf()))
                .andExpect(status().isNoContent());

        mvc.perform(get("/api/calendar-subscriptions").with(user("student@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.configured").value(false));
        assertThat(jdbc.queryForObject("select count(*) from calendar_subscriptions", Integer.class)).isZero();
    }

    private void saveSubscription(String email, String url) throws Exception {
        mvc.perform(put("/api/calendar-subscriptions")
                        .with(user(email)).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"url\":\"" + url + "\"}"))
                .andExpect(status().isOk());
    }

    private UUID insertUser(String email) {
        UUID id = UUID.randomUUID();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into users (id, email, password_hash, email_verified, created_at, updated_at)
                values (?, ?, ?, false, ?, ?)
                """, id, email, "hash", now, now);
        return id;
    }

    private byte[] calendar(String uid, String summary, String startsAt) {
        return calendarWithEvents(event(uid, summary, startsAt));
    }

    private byte[] calendarWithEvents(String... events) {
        String content = "BEGIN:VCALENDAR\n"
                + "VERSION:2.0\n"
                + "PRODID:-//Serinder//Subscription Test//EN\n"
                + String.join("", events)
                + "END:VCALENDAR\n";
        return content.replace("\n", "\r\n")
                .getBytes(StandardCharsets.UTF_8);
    }

    private String event(String uid, String summary, String startsAt) {
        return """
                BEGIN:VEVENT
                UID:%s
                SUMMARY:%s
                CATEGORIES:Algorithms
                DTSTART:%s
                DTEND:20260721T030000Z
                END:VEVENT
                """.formatted(uid, summary, startsAt);
    }
}
