package com.serinder.ecampus;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.http.MediaType.APPLICATION_JSON;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.UUID;
import org.hamcrest.Matchers;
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
class EcampusSyncControllerTest {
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

    @MockitoBean EcampusScheduleConnectionService scheduleConnections;
    @MockitoBean EcampusDocumentSyncService documentSync;
    @MockitoBean EcampusNoticeSyncService noticeSync;
    @MockitoBean EcampusSyncJobService syncJobs;

    private UUID userId;

    @BeforeEach
    void createUser() {
        jdbc.update("delete from users");
        userId = UUID.randomUUID();
        OffsetDateTime now = OffsetDateTime.parse("2026-08-09T08:00:00Z");
        jdbc.update("""
                insert into users (id, email, password_hash, email_verified, created_at, updated_at)
                values (?, ?, ?, false, ?, ?)
                """, userId, "student@example.com", "hash", now, now);
    }

    @Test
    void authenticatedRequestWithCsrfConnectsScheduleSubscription() throws Exception {
        Instant refreshedAt = Instant.parse("2026-08-02T00:00:00Z");
        when(scheduleConnections.connect(userId, "22010000", "secret-password"))
                .thenReturn(new EcampusScheduleConnectionResponse(12, true, refreshedAt));

        mvc.perform(authenticatedPost("/api/ecampus/schedules/connect"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.scheduleCount").value(12))
                .andExpect(jsonPath("$.autoRefreshEnabled").value(true))
                .andExpect(jsonPath("$.lastRefreshedAt").value(refreshedAt.toString()))
                .andExpect(jsonPath("$.documentCount").doesNotExist())
                .andExpect(content().string(Matchers.not(
                        Matchers.containsString("secret-password"))));

        verify(scheduleConnections).connect(userId, "22010000", "secret-password");
    }

    @Test
    void startsAndReadsAScheduleConnectionJob() throws Exception {
        UUID jobId = UUID.randomUUID();
        EcampusSyncJobResponse running = new EcampusSyncJobResponse(
                jobId,
                EcampusSyncJobType.SCHEDULES,
                EcampusSyncJobStatus.RUNNING,
                EcampusSyncStep.FETCHING_CALENDAR,
                1,
                4,
                3,
                null,
                null,
                null,
                null,
                null,
                null);
        when(syncJobs.startSchedules(userId, "22010000", "secret-password"))
                .thenReturn(running);
        when(syncJobs.get(userId, jobId)).thenReturn(running);

        mvc.perform(authenticatedPost("/api/ecampus/schedules/connect-jobs"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.jobId").value(jobId.toString()))
                .andExpect(jsonPath("$.type").value("SCHEDULES"))
                .andExpect(jsonPath("$.status").value("RUNNING"))
                .andExpect(jsonPath("$.step").value("FETCHING_CALENDAR"))
                .andExpect(jsonPath("$.completedSteps").value(1))
                .andExpect(jsonPath("$.totalSteps").value(4))
                .andExpect(content().string(Matchers.not(
                        Matchers.containsString("secret-password"))));

        mvc.perform(get("/api/ecampus/sync-jobs/{jobId}", jobId)
                        .with(user("student@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.jobId").value(jobId.toString()));

        verify(syncJobs).startSchedules(userId, "22010000", "secret-password");
        verify(syncJobs).get(userId, jobId);
    }

    @Test
    void startsANoticeSyncJob() throws Exception {
        UUID jobId = UUID.randomUUID();
        EcampusSyncJobResponse queued = new EcampusSyncJobResponse(
                jobId,
                EcampusSyncJobType.NOTICES,
                EcampusSyncJobStatus.QUEUED,
                EcampusSyncStep.AUTHENTICATING,
                0,
                3,
                0,
                null,
                null,
                null,
                null,
                null,
                null);
        when(syncJobs.startNotices(userId, "22010000", "secret-password"))
                .thenReturn(queued);

        mvc.perform(authenticatedPost("/api/ecampus/notices/sync-jobs"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.type").value("NOTICES"))
                .andExpect(jsonPath("$.status").value("QUEUED"))
                .andExpect(jsonPath("$.totalSteps").value(3));

        verify(syncJobs).startNotices(userId, "22010000", "secret-password");
    }

    @Test
    void authenticatedRequestWithCsrfSyncsDocuments() throws Exception {
        when(documentSync.sync(userId, "22010000", "secret-password"))
                .thenReturn(new EcampusDocumentSyncResponse(7, true));

        mvc.perform(authenticatedPost("/api/ecampus/documents/sync"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.documentCount").value(7))
                .andExpect(jsonPath("$.partial").value(true))
                .andExpect(jsonPath("$.scheduleCount").doesNotExist())
                .andExpect(content().string(Matchers.not(
                        Matchers.containsString("secret-password"))));

        verify(documentSync).sync(userId, "22010000", "secret-password");
    }

    @Test
    void authenticatedRequestWithCsrfSyncsOnlyNotices() throws Exception {
        when(noticeSync.sync(userId, "22010000", "secret-password"))
                .thenReturn(new EcampusNoticeSyncResponse(3, false));

        mvc.perform(authenticatedPost("/api/ecampus/notices/sync"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.noticeCount").value(3))
                .andExpect(jsonPath("$.partial").value(false))
                .andExpect(jsonPath("$.documentCount").doesNotExist())
                .andExpect(content().string(Matchers.not(
                        Matchers.containsString("secret-password"))));

        verify(noticeSync).sync(userId, "22010000", "secret-password");
    }

    @Test
    void listsOnlyTheAuthenticatedUsersStoredNotices() throws Exception {
        OffsetDateTime publishedAt = OffsetDateTime.parse("2026-04-07T17:18:00+09:00");
        OffsetDateTime now = OffsetDateTime.parse("2026-08-09T08:00:00Z");
        jdbc.update("""
                insert into ecampus_documents (
                    user_id, external_course_id, course_name, source_type, external_id,
                    title, body, body_html, author, published_at, source_url, content_hash,
                    last_synced_at, created_at, updated_at)
                values (?, ?, ?, 'NOTICE', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                userId,
                "31057",
                "폭력예방교육",
                "ubboard:article:329690:161699",
                "필수 이수 안내",
                "11월 30일까지 온라인으로 이수하세요.",
                "<p>11월 30일까지 <strong>온라인</strong>으로 이수하세요.</p>",
                "인권성평등센터 관리자",
                publishedAt,
                "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=329690&bwid=161699",
                "a".repeat(64),
                now,
                now,
                now);

        mvc.perform(get("/api/ecampus/notices")
                        .with(user("student@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.lastSyncedAt").value(now.toInstant().toString()))
                .andExpect(jsonPath("$.notices", Matchers.hasSize(1)))
                .andExpect(jsonPath("$.notices[0].id")
                        .value("ubboard:article:329690:161699"))
                .andExpect(jsonPath("$.notices[0].courseId").value("31057"))
                .andExpect(jsonPath("$.notices[0].courseName").value("폭력예방교육"))
                .andExpect(jsonPath("$.notices[0].title").value("필수 이수 안내"))
                .andExpect(jsonPath("$.notices[0].body")
                        .value("11월 30일까지 온라인으로 이수하세요."))
                .andExpect(jsonPath("$.notices[0].bodyHtml")
                        .value("<p>11월 30일까지 <strong>온라인</strong>으로 이수하세요.</p>"))
                .andExpect(jsonPath("$.notices[0].author").value("인권성평등센터 관리자"))
                .andExpect(jsonPath("$.notices[0].publishedAt")
                        .value("2026-04-07T08:18:00Z"))
                .andExpect(jsonPath("$.notices[0].sourceUrl")
                        .value("https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=329690&bwid=161699"));
    }

    @Test
    void noticeRouteRequiresAuthentication() throws Exception {
        mvc.perform(get("/api/ecampus/notices"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void oldCombinedSyncRouteIsNotMapped() throws Exception {
        mvc.perform(authenticatedPost("/api/ecampus/sync"))
                .andExpect(status().isNotFound());
    }

    @Test
    void scheduleAndDocumentRoutesRequireAuthenticationAndCsrf() throws Exception {
        String body = "{\"studentId\":\"22010000\",\"password\":\"secret-password\"}";

        for (String route : new String[] {
                "/api/ecampus/schedules/connect",
                "/api/ecampus/schedules/connect-jobs",
                "/api/ecampus/documents/sync",
                "/api/ecampus/notices/sync",
                "/api/ecampus/notices/sync-jobs"
        }) {
            mvc.perform(post(route)
                            .with(csrf())
                            .contentType(APPLICATION_JSON)
                            .content(body))
                    .andExpect(status().isUnauthorized());

            mvc.perform(post(route)
                            .with(user("student@example.com"))
                            .contentType(APPLICATION_JSON)
                            .content(body))
                    .andExpect(status().isForbidden());
        }
    }

    @Test
    void documentRouteRejectsInvalidCredentialsWithoutEchoingThem() throws Exception {
        String oversizedStudentId = "1".repeat(33);
        String oversizedPassword = "p".repeat(257);

        mvc.perform(post("/api/ecampus/documents/sync")
                        .with(user("student@example.com"))
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"studentId\":\"\",\"password\":\"\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("VALIDATION_ERROR"));

        mvc.perform(post("/api/ecampus/documents/sync")
                        .with(user("student@example.com"))
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"studentId":"%s","password":"%s"}
                                """.formatted(oversizedStudentId, oversizedPassword)))
                .andExpect(status().isBadRequest())
                .andExpect(content().string(Matchers.not(
                        Matchers.containsString(oversizedPassword))));
    }

    @Test
    void invalidEcampusCredentialsReturnSanitizedUnauthorized() throws Exception {
        when(scheduleConnections.connect(eq(userId), eq("22010000"), any(String.class)))
                .thenThrow(new EcampusAuthenticationException(
                        "ECAMPUS_INVALID_CREDENTIALS"));

        mvc.perform(authenticatedPost("/api/ecampus/schedules/connect")
                        .content("""
                                {"studentId":"22010000","password":"wrong-secret"}
                                """))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("ECAMPUS_INVALID_CREDENTIALS"))
                .andExpect(content().string(Matchers.not(
                        Matchers.containsString("wrong-secret"))));
    }

    @Test
    void requestStringRepresentationDoesNotContainPassword() {
        EcampusSyncRequest request =
                new EcampusSyncRequest("22010000", "secret-password");

        assertThat(request.toString()).doesNotContain("secret-password");
    }

    private static org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder authenticatedPost(
            String route) {
        return post(route)
                .with(user("student@example.com"))
                .with(csrf())
                .contentType(APPLICATION_JSON)
                .content("""
                        {"studentId":"22010000","password":"secret-password"}
                        """);
    }
}
