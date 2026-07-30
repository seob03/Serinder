package com.serinder.auth;

import static org.springframework.http.MediaType.APPLICATION_JSON;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.cookie;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.mock.web.MockHttpSession;
import jakarta.servlet.http.Cookie;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@SpringBootTest
@AutoConfigureMockMvc
class AuthControllerTest {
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

    @Autowired
    MockMvc mvc;

    @Autowired
    UserRepository users;

    @BeforeEach
    void cleanDatabase() {
        users.deleteAll();
    }

    @Test
    void signupCreatesAuthenticatedSession() throws Exception {
        mvc.perform(post("/api/auth/signup")
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"email\":\"student@example.com\",\"password\":\"strong-pass-123\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.email").value("student@example.com"))
                .andExpect(cookie().httpOnly("JSESSIONID", true));

        User saved = users.findByEmail("student@example.com").orElseThrow();
        assertThat(saved.getPasswordHash()).isNotEqualTo("strong-pass-123");
    }

    @Test
    void duplicateEmailReturnsConflictAfterNormalization() throws Exception {
        signup(" student@example.com ", "strong-pass-123");

        mvc.perform(post("/api/auth/signup")
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"email\":\"STUDENT@example.com\",\"password\":\"strong-pass-123\"}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value("EMAIL_ALREADY_EXISTS"));
    }

    @Test
    void passwordShorterThanTwelveCharactersIsRejected() throws Exception {
        mvc.perform(post("/api/auth/signup")
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"email\":\"student@example.com\",\"password\":\"short-pass\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("VALIDATION_ERROR"))
                .andExpect(jsonPath("$.fieldErrors.password").exists());
    }

    @Test
    void loginCreatesAuthenticatedSession() throws Exception {
        signup("student@example.com", "strong-pass-123");

        MvcResult login = mvc.perform(post("/api/auth/login")
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"email\":\" STUDENT@example.com \",\"password\":\"strong-pass-123\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.email").value("student@example.com"))
                .andExpect(cookie().httpOnly("JSESSIONID", true))
                .andReturn();

        mvc.perform(get("/api/auth/me").session((MockHttpSession) login.getRequest().getSession(false)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.email").value("student@example.com"));
    }

    @Test
    void meReturnsCurrentUserFromSavedSession() throws Exception {
        MvcResult signup = signup("student@example.com", "strong-pass-123");
        MockHttpSession session = (MockHttpSession) signup.getRequest().getSession(false);

        mvc.perform(get("/api/auth/me").session(session))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.email").value("student@example.com"));
    }

    @Test
    void invalidPasswordReturnsJsonUnauthorized() throws Exception {
        signup("student@example.com", "strong-pass-123");

        mvc.perform(post("/api/auth/login")
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"email\":\"student@example.com\",\"password\":\"wrong-password\"}"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("INVALID_CREDENTIALS"));
    }

    @Test
    void logoutInvalidatesSession() throws Exception {
        MvcResult signup = signup("student@example.com", "strong-pass-123");
        MockHttpSession session = (MockHttpSession) signup.getRequest().getSession(false);

        mvc.perform(post("/api/auth/logout").with(csrf()).session(session))
                .andExpect(status().isNoContent())
                .andExpect(cookie().maxAge("JSESSIONID", 0));

        mvc.perform(get("/api/auth/me"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("UNAUTHORIZED"));
    }

    @Test
    void csrfEndpointBootstrapsReadableCsrfCookie() throws Exception {
        mvc.perform(get("/api/auth/csrf"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.token").isNotEmpty())
                .andExpect(cookie().exists("XSRF-TOKEN"))
                .andExpect(cookie().httpOnly("XSRF-TOKEN", false));
    }

    @Test
    void signupWithoutCsrfReturnsJsonForbidden() throws Exception {
        mvc.perform(post("/api/auth/signup")
                        .contentType(APPLICATION_JSON)
                        .content("{\"email\":\"student@example.com\",\"password\":\"strong-pass-123\"}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value("CSRF_INVALID"));
    }

    @Test
    // Spring Security Test's csrf() post-processor replaces the singleton CsrfFilter
    // repository without restoring it; use a fresh context for the real SPA round trip.
    @DirtiesContext(methodMode = DirtiesContext.MethodMode.BEFORE_METHOD)
    void csrfCookieAndHeaderAuthorizeMutation() throws Exception {
        MvcResult csrfBootstrap = mvc.perform(get("/api/auth/csrf"))
                .andExpect(status().isOk())
                .andReturn();
        Cookie csrfCookie = csrfBootstrap.getResponse().getCookie("XSRF-TOKEN");

        mvc.perform(post("/api/auth/signup")
                        .cookie(csrfCookie)
                        .header("X-XSRF-TOKEN", csrfCookie.getValue())
                        .contentType(APPLICATION_JSON)
                        .content("{\"email\":\"student@example.com\",\"password\":\"strong-pass-123\"}"))
                .andExpect(status().isCreated());
    }

    @Test
    void loginRotatesExistingSessionAndSavesNewContext() throws Exception {
        signup("student@example.com", "strong-pass-123");
        MockHttpSession existingSession = new MockHttpSession();
        String originalSessionId = existingSession.getId();

        MvcResult login = mvc.perform(post("/api/auth/login")
                        .session(existingSession)
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"email\":\"student@example.com\",\"password\":\"strong-pass-123\"}"))
                .andExpect(status().isOk())
                .andReturn();
        MockHttpSession rotatedSession = (MockHttpSession) login.getRequest().getSession(false);

        assertThat(rotatedSession.getId()).isNotEqualTo(originalSessionId);
        mvc.perform(get("/api/auth/me").session(rotatedSession))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.email").value("student@example.com"));
    }

    @Test
    void staleSessionReturnsStandardJsonUnauthorized() throws Exception {
        MvcResult signup = signup("student@example.com", "strong-pass-123");
        MockHttpSession session = (MockHttpSession) signup.getRequest().getSession(false);
        users.deleteAll();

        mvc.perform(get("/api/auth/me").session(session))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("UNAUTHORIZED"))
                .andExpect(jsonPath("$.traceId").isNotEmpty());
    }

    private MvcResult signup(String email, String password) throws Exception {
        return mvc.perform(post("/api/auth/signup")
                        .with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"email":"%s","password":"%s"}
                                """.formatted(email, password)))
                .andExpect(status().isCreated())
                .andReturn();
    }
}
