package com.serinder.ecampus;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.http.MediaType.APPLICATION_JSON;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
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
    void oldCombinedSyncRouteIsNotMapped() throws Exception {
        mvc.perform(authenticatedPost("/api/ecampus/sync"))
                .andExpect(status().isNotFound());
    }

    @Test
    void scheduleAndDocumentRoutesRequireAuthenticationAndCsrf() throws Exception {
        String body = "{\"studentId\":\"22010000\",\"password\":\"secret-password\"}";

        for (String route : new String[] {
                "/api/ecampus/schedules/connect", "/api/ecampus/documents/sync"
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
