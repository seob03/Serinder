package com.serinder.recurrence;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.hasSize;
import static org.springframework.http.MediaType.APPLICATION_JSON;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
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
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.PostgreSQLContainer;

@SpringBootTest
@AutoConfigureMockMvc
class RecurringScheduleIntegrationTest {
    private static final PostgreSQLContainer<?> POSTGRES =
            new PostgreSQLContainer<>("postgres:17-alpine");

    static { POSTGRES.start(); }

    @DynamicPropertySource
    static void databaseProperties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
        registry.add("spring.datasource.username", POSTGRES::getUsername);
        registry.add("spring.datasource.password", POSTGRES::getPassword);
    }

    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired ObjectMapper json;

    @BeforeEach
    void setUp() {
        jdbc.update("delete from users");
        insertUser("repeat@example.com");
    }

    @Test
    void createsNumberedOccurrencesEveryNWeeksWithRelativeDeadlines() throws Exception {
        mvc.perform(post("/api/recurring-schedules")
                        .with(user("repeat@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {
                                  "baseTitle":"K-MOOC 강의",
                                  "firstDate":"2026-07-06",
                                  "intervalWeeks":2,
                                  "repeatUntil":"2026-08-03",
                                  "deadlineMode":"RELATIVE",
                                  "relativeAmount":1,
                                  "relativeUnit":"WEEK",
                                  "color":"#7C3AED",
                                  "important":true,
                                  "note":"매주 수강"
                                }
                                """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.baseTitle").value("K-MOOC 강의"))
                .andExpect(jsonPath("$.occurrences", hasSize(3)))
                .andExpect(jsonPath("$.occurrences[*].title",
                        contains("K-MOOC 강의 1회차", "K-MOOC 강의 2회차", "K-MOOC 강의 3회차")))
                .andExpect(jsonPath("$.occurrences[*].startsAt",
                        contains("2026-07-05T15:00:00Z", "2026-07-19T15:00:00Z", "2026-08-02T15:00:00Z")))
                .andExpect(jsonPath("$.occurrences[*].endsAt",
                        contains("2026-07-13T15:00:00Z", "2026-07-27T15:00:00Z", "2026-08-10T15:00:00Z")));
    }

    @Test
    void fixedDeadlineIsSharedAndMustNotPrecedeAnOccurrence() throws Exception {
        mvc.perform(post("/api/recurring-schedules")
                        .with(user("repeat@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content(fixedRequest("2026-07-31")))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.occurrences[*].endsAt",
                        contains("2026-07-31T15:00:00Z", "2026-07-31T15:00:00Z", "2026-07-31T15:00:00Z")));

        mvc.perform(post("/api/recurring-schedules")
                        .with(user("repeat@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content(fixedRequest("2026-07-15")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_RECURRING_SCHEDULE"));
    }

    @Test
    void updatePreservesCompletedMovedAndEditedOccurrencesButRegeneratesUntouchedFutureOnes() throws Exception {
        JsonNode created = createRelativeSchedule();
        JsonNode occurrences = created.get("occurrences");
        String scheduleId = created.get("id").asText();

        mvc.perform(patch("/api/todos/" + occurrences.get(0).get("id").asText())
                        .with(user("repeat@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"completed\":true}"))
                .andExpect(status().isOk());
        mvc.perform(patch("/api/calendar-items/PERSONAL_TODO/" + occurrences.get(1).get("id").asText() + "/placement")
                        .with(user("repeat@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"scheduledDate\":\"2099-07-22\",\"displayOrder\":0}"))
                .andExpect(status().isOk());
        mvc.perform(patch("/api/todos/" + occurrences.get(2).get("id").asText())
                        .with(user("repeat@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"title\":\"직접 수정한 강의\"}"))
                .andExpect(status().isOk());

        mvc.perform(patch("/api/recurring-schedules/" + scheduleId)
                        .with(user("repeat@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {
                                  "baseTitle":"새 강의",
                                  "firstDate":"2099-07-06",
                                  "intervalWeeks":1,
                                  "repeatUntil":"2099-08-10",
                                  "deadlineMode":"RELATIVE",
                                  "relativeAmount":3,
                                  "relativeUnit":"DAY",
                                  "color":"#0891B2",
                                  "important":false
                                }
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.occurrences[*].title",
                        org.hamcrest.Matchers.hasItems(
                                "K-MOOC 강의 1회차", "K-MOOC 강의 2회차", "직접 수정한 강의", "새 강의 4회차")));

        mvc.perform(get("/api/calendar-items")
                        .with(user("repeat@example.com"))
                        .param("from", "2099-07-01T00:00:00Z")
                        .param("to", "2099-09-01T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.title == 'K-MOOC 강의 1회차')].completed").value(true))
                .andExpect(jsonPath("$[?(@.title == 'K-MOOC 강의 2회차')].scheduledDate").value("2099-07-22"));
    }

    @Test
    void deletingScheduleDetachesProtectedOccurrencesAndRemovesUntouchedFutureOnes() throws Exception {
        JsonNode created = createRelativeSchedule();
        JsonNode occurrences = created.get("occurrences");
        String keptId = occurrences.get(0).get("id").asText();

        mvc.perform(patch("/api/todos/" + keptId)
                        .with(user("repeat@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"completed\":true}"))
                .andExpect(status().isOk());
        mvc.perform(delete("/api/recurring-schedules/" + created.get("id").asText())
                        .with(user("repeat@example.com")).with(csrf()))
                .andExpect(status().isNoContent());

        mvc.perform(get("/api/calendar-items")
                        .with(user("repeat@example.com"))
                        .param("from", "2099-07-01T00:00:00Z")
                        .param("to", "2099-09-01T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(1)))
                .andExpect(jsonPath("$[0].id").value(keptId));
    }

    private JsonNode createRelativeSchedule() throws Exception {
        String body = mvc.perform(post("/api/recurring-schedules")
                        .with(user("repeat@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {
                                  "baseTitle":"K-MOOC 강의",
                                  "firstDate":"2099-07-06",
                                  "intervalWeeks":2,
                                  "repeatUntil":"2099-08-03",
                                  "deadlineMode":"RELATIVE",
                                  "relativeAmount":1,
                                  "relativeUnit":"WEEK",
                                  "color":"#7C3AED",
                                  "important":true
                                }
                                """))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        return json.readTree(body);
    }

    private String fixedRequest(String deadline) {
        return """
                {
                  "baseTitle":"고정 마감",
                  "firstDate":"2026-07-06",
                  "intervalWeeks":1,
                  "repeatUntil":"2026-07-20",
                  "deadlineMode":"FIXED_DATE",
                  "fixedDeadline":"%s",
                  "color":"#2563EB",
                  "important":false
                }
                """.formatted(deadline);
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
}
