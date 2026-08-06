package com.serinder.todo;

import static org.hamcrest.Matchers.contains;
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
import java.util.List;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.Executors;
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
import org.testcontainers.utility.DockerImageName;

@SpringBootTest
@AutoConfigureMockMvc
class TodoColorPaletteIntegrationTest {
    private static final PostgreSQLContainer<?> POSTGRES =
            new PostgreSQLContainer<>(DockerImageName.parse("pgvector/pgvector:pg17")
                    .asCompatibleSubstituteFor("postgres"));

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
    @Autowired TodoColorService service;

    @BeforeEach
    void setUp() {
        jdbc.update("delete from users");
        insertUser("palette-a@example.com");
        insertUser("palette-b@example.com");
    }

    @Test
    void initializesNamedDefaultsCreatesCustomColorsAndKeepsPaletteUserScoped() throws Exception {
        mvc.perform(get("/api/todo-colors").with(user("palette-a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].label").value(contains("기본 색상 1", "기본 색상 2")))
                .andExpect(jsonPath("$[*].color").value(contains("#7B2336", "#2563EB")))
                .andExpect(jsonPath("$[*].displayOrder").value(contains(0, 1)))
                .andExpect(jsonPath("$[0].builtIn").doesNotExist());

        String created = mvc.perform(post("/api/todo-colors")
                        .with(user("palette-a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"label\":\"운영체제\",\"color\":\"#a1b2c3\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.label").value("운영체제"))
                .andExpect(jsonPath("$.color").value("#A1B2C3"))
                .andExpect(jsonPath("$.displayOrder").value(2))
                .andReturn().getResponse().getContentAsString();
        String customId = json.readTree(created).get("id").asText();

        mvc.perform(post("/api/todo-colors").with(user("palette-a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"label\":\"중복\",\"color\":\"#A1B2C3\"}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value("TODO_COLOR_ALREADY_EXISTS"));
        mvc.perform(post("/api/todo-colors").with(user("palette-a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"label\":\"잘못된 색\",\"color\":\"#fff\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("VALIDATION_ERROR"));

        mvc.perform(get("/api/todo-colors").with(user("palette-b@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[2]").doesNotExist());
        mvc.perform(delete("/api/todo-colors/" + customId)
                        .with(user("palette-b@example.com")).with(csrf()))
                .andExpect(status().isNotFound());
    }

    @Test
    void updatesNamedColorsAndPreventsDeletingTheLastOne() throws Exception {
        String initial = mvc.perform(get("/api/todo-colors").with(user("palette-a@example.com")))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        JsonNode colors = json.readTree(initial);
        String firstId = colors.get(0).get("id").asText();
        String secondId = colors.get(1).get("id").asText();

        mvc.perform(patch("/api/todo-colors/" + firstId)
                        .with(user("palette-a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"label\":\"시험 준비\",\"color\":\"#445566\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.label").value("시험 준비"))
                .andExpect(jsonPath("$.color").value("#445566"));

        mvc.perform(delete("/api/todo-colors/" + firstId).with(user("palette-a@example.com")).with(csrf()))
                .andExpect(status().isNoContent());
        mvc.perform(delete("/api/todo-colors/" + secondId).with(user("palette-a@example.com")).with(csrf()))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("MINIMUM_TODO_COLOR"));
    }

    @Test
    void removingAPaletteColorDoesNotInvalidateExistingTodosWithThatColor() throws Exception {
        String created = mvc.perform(post("/api/todo-colors")
                        .with(user("palette-a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"label\":\"기존 Todo 색\",\"color\":\"#123456\"}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String colorId = json.readTree(created).get("id").asText();
        String todo = mvc.perform(post("/api/todos").with(user("palette-a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Keep my color","dueAt":"2026-07-20T03:00:00Z",
                                 "allDay":false,"color":"#123456"}
                                """))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String todoId = json.readTree(todo).get("id").asText();

        mvc.perform(delete("/api/todo-colors/" + colorId).with(user("palette-a@example.com")).with(csrf()))
                .andExpect(status().isNoContent());
        mvc.perform(patch("/api/todos/" + todoId).with(user("palette-a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"title\":\"Still colored\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.color").value("#123456"));
    }

    @Test
    void serializesConcurrentPaletteWritesForEachUser() throws Exception {
        UUID userId = jdbc.queryForObject(
                "select id from users where email = ?",
                UUID.class,
                "palette-a@example.com");
        service.all(userId);
        List<String> customColors = List.of("#100001", "#100002", "#100003", "#100004");
        var executor = Executors.newFixedThreadPool(customColors.size());
        try {
            var start = new java.util.concurrent.CountDownLatch(1);
            List<Callable<TodoColorService.Response>> requests = customColors.stream()
                    .<Callable<TodoColorService.Response>>map(color -> () -> {
                        start.await();
                        return service.create(userId, "색상 " + color, color);
                    })
                    .toList();
            var futures = requests.stream().map(executor::submit).toList();
            start.countDown();
            for (var future : futures) future.get();
        } finally {
            executor.shutdownNow();
        }

        List<Integer> orders = service.all(userId).stream()
                .map(TodoColorService.Response::displayOrder)
                .toList();
        org.assertj.core.api.Assertions.assertThat(orders)
                .containsExactly(0, 1, 2, 3, 4, 5);
    }

    private void insertUser(String email) {
        UUID id = UUID.randomUUID();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into users (id, email, password_hash, email_verified, created_at, updated_at)
                values (?, ?, ?, false, ?, ?)
                """, id, email, "hash", now, now);
    }
}
