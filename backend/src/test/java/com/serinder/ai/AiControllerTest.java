package com.serinder.ai;

import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.http.MediaType.APPLICATION_JSON;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.net.URI;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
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
class AiControllerTest {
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
    @MockitoBean RagAnswerService answers;

    private UUID userId;

    @BeforeEach
    void createUser() {
        jdbc.update("delete from users");
        userId = UUID.randomUUID();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into users (id, email, password_hash, email_verified, created_at, updated_at)
                values (?, ?, ?, false, ?, ?)
                """, userId, "ai-user@example.com", "hash", now, now);
    }

    @Test
    void authenticatedQuestionUsesCurrentUserAndReturnsAnswerWithSources()
            throws Exception {
        when(answers.answer(userId, "운영체제 과제 제출 형식이 뭐야?"))
                .thenReturn(new AiAnswer(
                        "PDF와 소스 코드를 제출해야 해요.",
                        List.of(new AiSource(
                                "운영체제",
                                "과제 2 안내",
                                URI.create(
                                        "https://ecampus.sejong.ac.kr/mod/assign/view.php?id=123")))));

        mvc.perform(post("/api/ai/questions")
                        .with(user("ai-user@example.com"))
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"question":"운영체제 과제 제출 형식이 뭐야?"}
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.answer")
                        .value("PDF와 소스 코드를 제출해야 해요."))
                .andExpect(jsonPath("$.sources[0].courseName").value("운영체제"))
                .andExpect(jsonPath("$.sources[0].title").value("과제 2 안내"))
                .andExpect(jsonPath("$.sources[0].url").value(
                        "https://ecampus.sejong.ac.kr/mod/assign/view.php?id=123"));

        verify(answers).answer(userId, "운영체제 과제 제출 형식이 뭐야?");
    }

    @Test
    void requiresAuthenticationAndCsrf() throws Exception {
        String body = "{\"question\":\"질문\"}";

        mvc.perform(post("/api/ai/questions")
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isUnauthorized());

        mvc.perform(post("/api/ai/questions")
                        .with(user("ai-user@example.com"))
                        .contentType(APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isForbidden());
    }

    @Test
    void rejectsBlankAndOversizedQuestions() throws Exception {
        mvc.perform(post("/api/ai/questions")
                        .with(user("ai-user@example.com"))
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"question\":\"   \"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("VALIDATION_ERROR"));

        mvc.perform(post("/api/ai/questions")
                        .with(user("ai-user@example.com"))
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"question\":\"%s\"}".formatted("가".repeat(1_001))))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("VALIDATION_ERROR"));
    }

    @Test
    void exposesNoAiMutationEndpoint() throws Exception {
        mvc.perform(post("/api/ai/questions/events")
                        .with(user("ai-user@example.com"))
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"AI가 만든 일정\"}"))
                .andExpect(status().isNotFound());
    }
}
