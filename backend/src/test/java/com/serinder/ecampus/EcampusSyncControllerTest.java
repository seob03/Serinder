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

    @MockitoBean EcampusSyncService syncService;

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
    void authenticatedRequestWithCsrfRunsOneShotSync() throws Exception {
        when(syncService.sync(userId, "22010000", "secret-password"))
                .thenReturn(new EcampusSyncResponse(12, 0, false));

        mvc.perform(post("/api/ecampus/sync")
                        .with(user("student@example.com"))
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"studentId":"22010000","password":"secret-password"}
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.scheduleCount").value(12))
                .andExpect(jsonPath("$.documentCount").value(0))
                .andExpect(jsonPath("$.partial").value(false))
                .andExpect(content().string(Matchers.not(
                        Matchers.containsString("secret-password"))));

        verify(syncService).sync(userId, "22010000", "secret-password");
    }

    @Test
    void requiresAuthenticationAndCsrf() throws Exception {
        String body = "{\"studentId\":\"22010000\",\"password\":\"secret-password\"}";

        mvc.perform(post("/api/ecampus/sync")
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isUnauthorized());

        mvc.perform(post("/api/ecampus/sync")
                        .with(user("student@example.com"))
                        .contentType(APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isForbidden());
    }

    @Test
    void rejectsBlankOrOversizedCredentialsWithoutEchoingThem() throws Exception {
        String oversizedStudentId = "1".repeat(33);
        String oversizedPassword = "p".repeat(257);

        mvc.perform(post("/api/ecampus/sync")
                        .with(user("student@example.com"))
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"studentId\":\"\",\"password\":\"\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("VALIDATION_ERROR"));

        mvc.perform(post("/api/ecampus/sync")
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
        when(syncService.sync(eq(userId), eq("22010000"), any(String.class)))
                .thenThrow(new EcampusAuthenticationException(
                        "ECAMPUS_INVALID_CREDENTIALS"));

        mvc.perform(post("/api/ecampus/sync")
                        .with(user("student@example.com"))
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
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
}
