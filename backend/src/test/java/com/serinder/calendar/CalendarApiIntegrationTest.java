package com.serinder.calendar;

import static org.hamcrest.Matchers.containsInAnyOrder;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.http.MediaType.APPLICATION_JSON;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.serinder.course.Course;
import com.serinder.course.CourseRepository;
import com.serinder.event.EventRepository;
import com.serinder.event.ImportedEvent;
import com.serinder.todo.PersonalTodo;
import com.serinder.todo.TodoRepository;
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
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@SpringBootTest
@AutoConfigureMockMvc
class CalendarApiIntegrationTest {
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
    @Autowired CourseRepository courses;
    @Autowired EventRepository events;
    @Autowired TodoRepository todos;

    private UUID userA;
    private UUID userB;
    private Course courseA;
    private Course courseB;
    private ImportedEvent eventA;
    private ImportedEvent eventB;

    @BeforeEach
    void setUp() {
        jdbc.update("delete from users");
        userA = insertUser("a@example.com");
        userB = insertUser("b@example.com");
        Instant now = Instant.parse("2026-07-01T00:00:00Z");
        courseA = courses.saveAndFlush(new Course(UUID.randomUUID(), userA, "Algorithms", "algorithms", "#2563EB", now));
        courseB = courses.saveAndFlush(new Course(UUID.randomUUID(), userB, "Private", "private", "#DC2626", now));
        eventA = events.saveAndFlush(event(userA, courseA, "event-a", "Lecture", "2026-07-20T01:00:00Z"));
        eventB = events.saveAndFlush(event(userB, courseB, "event-b", "Secret", "2026-07-20T02:00:00Z"));
    }

    @Test
    void calendarItemsMixEventsAndTodosWithoutLeakingOtherUsers() throws Exception {
        createTodo("Read chapter", "2026-07-19T01:00:00Z", false);

        mvc.perform(get("/api/calendar-items")
                        .with(user("a@example.com"))
                        .param("from", "2026-07-01T00:00:00Z")
                        .param("to", "2026-08-01T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].type", containsInAnyOrder("IMPORTED_EVENT", "PERSONAL_TODO")))
                .andExpect(jsonPath("$[*].title", containsInAnyOrder("Lecture", "Read chapter")))
                .andExpect(jsonPath("$[*].ownerId").doesNotExist());
    }

    @Test
    void calendarItemsValidateRangeAndApplyCourseAndCompletedFilters() throws Exception {
        mvc.perform(patch("/api/events/" + eventA.getId() + "/state")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"completed\":true,\"note\":\"done\"}"))
                .andExpect(status().isOk());

        mvc.perform(get("/api/calendar-items")
                        .with(user("a@example.com"))
                        .param("from", "2026-07-01T00:00:00Z")
                        .param("to", "2026-08-01T00:00:00Z")
                        .param("courseIds", courseA.getId().toString())
                        .param("includeCompleted", "false"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$").isEmpty());

        mvc.perform(get("/api/calendar-items")
                        .with(user("a@example.com"))
                        .param("from", "2026-08-01T00:00:00Z")
                        .param("to", "2026-07-01T00:00:00Z"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_RANGE"));
    }

    @Test
    void eventRangeUsesHalfOpenStartDateBoundaries() throws Exception {
        Instant now = Instant.now();
        events.saveAndFlush(new ImportedEvent(
                UUID.randomUUID(), userA, courseA.getId(), "old-point", "Old point", null,
                Instant.parse("2026-06-30T23:00:00Z"), null, false, null,
                ImportedEvent.SourceStatus.ACTIVE, null, now));
        events.saveAndFlush(new ImportedEvent(
                UUID.randomUUID(), userA, courseA.getId(), "ends-at-from", "Ends at from", null,
                Instant.parse("2026-06-30T22:00:00Z"), Instant.parse("2026-07-01T00:00:00Z"), false, null,
                ImportedEvent.SourceStatus.ACTIVE, null, now));
        events.saveAndFlush(new ImportedEvent(
                UUID.randomUUID(), userA, courseA.getId(), "overlap", "Overlapping", null,
                Instant.parse("2026-06-30T22:00:00Z"), Instant.parse("2026-07-01T00:00:01Z"), false, null,
                ImportedEvent.SourceStatus.ACTIVE, null, now));

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-01T00:00:00Z")
                        .param("to", "2026-08-01T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].title").value(contains("Lecture")));
    }

    @Test
    void calendarItemsExcludeEarlierEventsEvenWhenTheirDeadlineOverlapsTheRange() throws Exception {
        ImportedEvent spanningEvent = events.saveAndFlush(new ImportedEvent(
                UUID.randomUUID(), userA, courseA.getId(), "spanning-event", "Spanning event", null,
                Instant.parse("2026-07-01T00:00:00Z"), Instant.parse("2026-08-01T00:00:00Z"), false, null,
                ImportedEvent.SourceStatus.ACTIVE, null, Instant.now()));

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-14T00:00:00Z")
                        .param("to", "2026-07-21T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id")
                        .value(org.hamcrest.Matchers.not(hasItem(spanningEvent.getId().toString()))));
    }

    @Test
    void calendarItemsExcludeEarlierOpenEndedEventsFromLaterRanges() throws Exception {
        ImportedEvent openEndedEvent = events.saveAndFlush(new ImportedEvent(
                UUID.randomUUID(), userA, courseA.getId(), "open-ended-event", "Open-ended event", null,
                Instant.parse("2026-07-01T00:00:00Z"), null, false, null,
                ImportedEvent.SourceStatus.ACTIVE, null, Instant.now()));

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-14T00:00:00Z")
                        .param("to", "2026-07-21T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id")
                        .value(org.hamcrest.Matchers.not(hasItem(openEndedEvent.getId().toString()))));
    }

    @Test
    void eventStateTracksCompletionTimeAndSourceFieldsRemainImmutable() throws Exception {
        mvc.perform(patch("/api/events/" + eventA.getId() + "/state")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"completed\":true}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.title").value("Lecture"))
                .andExpect(jsonPath("$.completed").value(true))
                .andExpect(jsonPath("$.completedAt").isNotEmpty())
                .andExpect(jsonPath("$.note").doesNotExist());

        mvc.perform(patch("/api/events/" + eventA.getId() + "/state")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"completed\":false}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.completed").value(false));

        mvc.perform(patch("/api/events/" + eventA.getId() + "/state")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"completed\":false,\"note\":null,\"title\":\"tampered\"}"))
                .andExpect(status().isOk());

        mvc.perform(get("/api/events/" + eventA.getId()).with(user("a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.title").value("Lecture"));
    }

    @Test
    void eventImportanceIsPatchedAndPreservedInCalendarResponses() throws Exception {
        mvc.perform(patch("/api/events/" + eventA.getId() + "/state")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"important\":true}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.important").value(true));

        mvc.perform(patch("/api/events/" + eventA.getId() + "/state")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"completed\":true}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.important").value(true));

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-19T15:00:00Z")
                        .param("to", "2026-07-20T15:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.id == '" + eventA.getId() + "')].important").value(hasItem(true)));
    }

    @Test
    void importedEventDeletionIsNotSupported() throws Exception {
        mvc.perform(delete("/api/events/" + eventA.getId())
                        .with(user("a@example.com")).with(csrf()))
                .andExpect(status().isMethodNotAllowed());

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-01T00:00:00Z")
                        .param("to", "2026-08-01T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id")
                        .value(hasItem(eventA.getId().toString())));
        mvc.perform(get("/api/events/" + eventA.getId()).with(user("a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value(eventA.getId().toString()));
        org.assertj.core.api.Assertions.assertThat(
                events.findByIdAndUserId(eventA.getId(), userA).orElseThrow().getSourceStatus())
                .isEqualTo(ImportedEvent.SourceStatus.ACTIVE);
    }

    @Test
    void otherUsersEventLooksMissing() throws Exception {
        mvc.perform(patch("/api/events/" + eventB.getId() + "/state")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"completed\":true,\"note\":\"x\"}"))
                .andExpect(status().isNotFound());
    }

    @Test
    void todoCreateUpdateAndDeleteAreScoped() throws Exception {
        String response = mvc.perform(post("/api/todos")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"Read\",\"note\":null,\"dueAt\":\"2026-07-20T03:00:00Z\",\"allDay\":false}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.type").value("PERSONAL_TODO"))
                .andReturn().getResponse().getContentAsString();
        String todoId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(response).get("id").asText();

        mvc.perform(patch("/api/todos/" + todoId)
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"Read twice\",\"completed\":true}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.title").value("Read twice"))
                .andExpect(jsonPath("$.completedAt").isNotEmpty());

        mvc.perform(delete("/api/todos/" + todoId).with(user("b@example.com")).with(csrf()))
                .andExpect(status().isNotFound());
        mvc.perform(delete("/api/todos/" + todoId).with(user("a@example.com")).with(csrf()))
                .andExpect(status().isNoContent());
    }

    @Test
    void newTodosReceiveIncreasingDefaultDisplayOrdersPerUser() throws Exception {
        mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"First\",\"dueAt\":\"2026-07-20\",\"allDay\":true}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.displayOrder").value(0));

        mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"Second\",\"dueAt\":\"2026-07-20\",\"allDay\":true}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.displayOrder").value(1));

        mvc.perform(post("/api/todos").with(user("b@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"Private first\",\"dueAt\":\"2026-07-20\",\"allDay\":true}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.displayOrder").value(0));
    }

    @Test
    void allDayTodoAcceptsDateOnlyAtSeoulBoundaryWhileTimedTodoKeepsInstant() throws Exception {
        mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"All day\",\"dueAt\":\"2026-07-20\",\"allDay\":true}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.startsAt").value("2026-07-19T15:00:00Z"));

        mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"Timed\",\"dueAt\":\"2026-07-20T03:04:05Z\",\"allDay\":false}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.startsAt").value("2026-07-20T03:04:05Z"));
    }

    @Test
    void todoResponsesDoNotExposeRemovedNotes() throws Exception {
        String response = mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"With note\",\"note\":\"keep me\",\"dueAt\":\"2026-07-20T03:00:00Z\",\"allDay\":false}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String todoId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(response).get("id").asText();

        mvc.perform(patch("/api/todos/" + todoId).with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"completed\":true}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.note").doesNotExist());
        mvc.perform(patch("/api/todos/" + todoId).with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"note\":null}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.note").doesNotExist());
    }

    @Test
    void todoValidationRequiresTitleAndDueAt() throws Exception {
        mvc.perform(post("/api/todos")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"\",\"allDay\":false}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.fieldErrors.title").exists())
                .andExpect(jsonPath("$.fieldErrors.dueAt").exists());
    }

    @Test
    void todoDeadlineDoesNotMakeItAppearAfterItsStartDate() throws Exception {
        String response = mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Summer project","dueAt":"2026-07-01T00:00:00Z",
                                 "endsAt":"2026-08-01T00:00:00Z","allDay":false,
                                 "color":"#7C3AED","important":true,"displayOrder":4}
                                """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.startsAt").value("2026-07-01T00:00:00Z"))
                .andExpect(jsonPath("$.endsAt").value("2026-08-01T00:00:00Z"))
                .andExpect(jsonPath("$.color").value("#7C3AED"))
                .andExpect(jsonPath("$.important").value(true))
                .andExpect(jsonPath("$.displayOrder").value(0))
                .andReturn().getResponse().getContentAsString();
        String todoId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(response).get("id").asText();

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-14T00:00:00Z")
                        .param("to", "2026-07-21T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id")
                        .value(org.hamcrest.Matchers.not(hasItem(todoId))));
    }

    @Test
    void calendarItemsUseDisplayOrderBeforeTimeWithinTheSameSeoulDate() throws Exception {
        createTodo("Early order", "2026-07-20T00:00:00Z", false);
        String earlyResponse = mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"Late order\",\"dueAt\":\"2026-07-20T05:00:00Z\",\"allDay\":false,\"displayOrder\":1}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String lateId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(earlyResponse).get("id").asText();

        String earlyId = jdbc.queryForObject(
                "select id from personal_todos where user_id = ? and title = 'Early order'", String.class, userA);
        mvc.perform(post("/api/calendar-items/reorder").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("""
                                {"date":"2026-07-20","items":[
                                  {"type":"IMPORTED_EVENT","id":"%s","displayOrder":0},
                                  {"type":"PERSONAL_TODO","id":"%s","displayOrder":1},
                                  {"type":"PERSONAL_TODO","id":"%s","displayOrder":2}
                                ]}
                                """.formatted(eventA.getId(), lateId, earlyId)))
                .andExpect(status().isNoContent());

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-19T15:00:00Z")
                        .param("to", "2026-07-20T15:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].title").value(contains("Lecture", "Late order", "Early order")))
                .andExpect(jsonPath("$[1].id").value(lateId));
    }

    @Test
    void reorderPersistsOnlyTheStartDateOrderForImportedEventsAndTodos() throws Exception {
        ImportedEvent spanning = events.saveAndFlush(new ImportedEvent(
                UUID.randomUUID(), userA, courseA.getId(), "reorder-event", "Spanning event", null,
                Instant.parse("2026-07-20T01:00:00Z"), Instant.parse("2026-07-22T01:00:00Z"), false, null,
                ImportedEvent.SourceStatus.ACTIVE, null, Instant.now()));
        PersonalTodo todo = todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userA, "Spanning todo", null,
                Instant.parse("2026-07-20T02:00:00Z"), Instant.parse("2026-07-22T02:00:00Z"), false,
                false, null, "#2563EB", false, null, 7, Instant.now()));

        mvc.perform(post("/api/calendar-items/reorder").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"date":"2026-07-20","items":[
                                  {"type":"IMPORTED_EVENT","id":"%s","displayOrder":0},
                                  {"type":"PERSONAL_TODO","id":"%s","displayOrder":1}
                                ]}
                                """.formatted(spanning.getId(), todo.getId())))
                .andExpect(status().isNoContent());
        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-19T15:00:00Z")
                        .param("to", "2026-07-22T15:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.id == '" + spanning.getId()
                        + "')].displayOrderByDate['2026-07-20']").value(hasItem(0)))
                .andExpect(jsonPath("$[?(@.id == '" + todo.getId()
                        + "')].displayOrderByDate['2026-07-20']").value(hasItem(1)))
                .andExpect(jsonPath("$[?(@.id == '" + todo.getId()
                        + "')].displayOrderByDate['2026-07-21']").isEmpty())
                .andExpect(jsonPath("$[?(@.id == '" + todo.getId() + "')].displayOrder").value(hasItem(1)));
    }

    @Test
    void reorderUsesTheUserPlacementDateAfterAnItemMoves() throws Exception {
        mvc.perform(patch("/api/calendar-items/IMPORTED_EVENT/" + eventA.getId() + "/placement")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"scheduledDate\":\"2026-07-21\",\"folderId\":null,\"displayOrder\":0}"))
                .andExpect(status().isOk());

        mvc.perform(post("/api/calendar-items/reorder").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"date":"2026-07-21","items":[
                                  {"type":"IMPORTED_EVENT","id":"%s","displayOrder":0}
                                ]}
                                """.formatted(eventA.getId())))
                .andExpect(status().isNoContent());

        Integer persistedOrder = jdbc.queryForObject("""
                select display_order from calendar_item_order_overrides
                where user_id = ? and calendar_date = date '2026-07-21'
                  and item_type = 'IMPORTED_EVENT' and item_id = ?
                """, Integer.class, userA, eventA.getId());
        org.assertj.core.api.Assertions.assertThat(persistedOrder).isZero();
    }

    @Test
    void reorderRejectsForeignItemsWithoutPartiallyUpdatingOwnedItems() throws Exception {
        mvc.perform(post("/api/calendar-items/reorder").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"date":"2026-07-20","items":[
                                  {"type":"IMPORTED_EVENT","id":"%s","displayOrder":4}
                                ]}
                                """.formatted(eventA.getId())))
                .andExpect(status().isNoContent());

        mvc.perform(post("/api/calendar-items/reorder").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"date":"2026-07-20","items":[
                                  {"type":"IMPORTED_EVENT","id":"%s","displayOrder":9},
                                  {"type":"IMPORTED_EVENT","id":"%s","displayOrder":0}
                                ]}
                                """.formatted(eventA.getId(), eventB.getId())))
                .andExpect(status().isNotFound());

        Integer persistedOrder = jdbc.queryForObject("""
                select display_order from calendar_item_order_overrides
                where user_id = ? and calendar_date = date '2026-07-20'
                  and item_type = 'IMPORTED_EVENT' and item_id = ?
                """, Integer.class, userA, eventA.getId());
        org.assertj.core.api.Assertions.assertThat(persistedOrder).isEqualTo(4);
    }

    @Test
    void todoLibraryReturnsAllOwnedTodosWithoutCalendarRangeLimits() throws Exception {
        PersonalTodo outsideCalendarRange = todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userA, "Someday", Instant.parse("2035-01-01T00:00:00Z"),
                false, false, null, Instant.now()));
        todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userB, "Private someday", Instant.parse("2035-01-01T00:00:00Z"),
                false, false, null, Instant.now()));

        mvc.perform(get("/api/todos/library").with(user("a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id").value(hasItem(outsideCalendarRange.getId().toString())))
                .andExpect(jsonPath("$[*].title").value(org.hamcrest.Matchers.not(hasItem("Private someday"))));
    }

    @Test
    void allTodosReturnsOwnedTodoDetailsForAgentTargetResolution() throws Exception {
        PersonalTodo todo = todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userA, "운영체제 과제1", Instant.parse("2026-09-10T00:00:00Z"),
                false, false, null, Instant.now()));
        todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userB, "Private task", Instant.parse("2026-09-10T00:00:00Z"),
                false, false, null, Instant.now()));

        mvc.perform(get("/api/todos/all").with(user("a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id").value(hasItem(todo.getId().toString())))
                .andExpect(jsonPath("$[*].title").value(hasItem("운영체제 과제1")))
                .andExpect(jsonPath("$[*].title").value(org.hamcrest.Matchers.not(hasItem("Private task"))));
    }

    @Test
    void libraryReorderPersistsTheWholeRootOrderAtomically() throws Exception {
        PersonalTodo first = todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userA, "First library todo", Instant.parse("2026-08-10T00:00:00Z"),
                false, false, null, Instant.now()));
        PersonalTodo second = todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userA, "Second library todo", Instant.parse("2026-08-11T00:00:00Z"),
                false, false, null, Instant.now()));

        mvc.perform(patch("/api/calendar-items/PERSONAL_TODO/" + first.getId() + "/placement")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"scheduledDate\":null,\"folderId\":null,\"displayOrder\":0}"))
                .andExpect(status().isOk());
        mvc.perform(patch("/api/calendar-items/PERSONAL_TODO/" + second.getId() + "/placement")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"scheduledDate\":null,\"folderId\":null,\"displayOrder\":1}"))
                .andExpect(status().isOk());

        mvc.perform(post("/api/calendar-items/library/reorder")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"folderId":null,"items":[
                                  {"type":"PERSONAL_TODO","id":"%s","displayOrder":0},
                                  {"type":"PERSONAL_TODO","id":"%s","displayOrder":1}
                                ]}
                                """.formatted(second.getId(), first.getId())))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].id").value(second.getId().toString()))
                .andExpect(jsonPath("$[0].displayOrder").value(0))
                .andExpect(jsonPath("$[1].id").value(first.getId().toString()))
                .andExpect(jsonPath("$[1].displayOrder").value(1));

        mvc.perform(get("/api/calendar-items/library").with(user("a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.id == '" + second.getId() + "')].displayOrder").value(hasItem(0)))
                .andExpect(jsonPath("$[?(@.id == '" + first.getId() + "')].displayOrder").value(hasItem(1)));
    }

    @Test
    void placementMovesTheSameImportedEventBetweenCalendarAndLibraryWithoutChangingItsDeadline() throws Exception {
        String folderResponse = mvc.perform(post("/api/todo-folders")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"Physics\"}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String folderId = new com.fasterxml.jackson.databind.ObjectMapper()
                .readTree(folderResponse).get("id").asText();
        String deadline = eventA.getEndsAt().toString();

        mvc.perform(patch("/api/calendar-items/IMPORTED_EVENT/" + eventA.getId() + "/placement")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"scheduledDate":null,"folderId":"%s","displayOrder":0}
                                """.formatted(folderId)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.inLibrary").value(true))
                .andExpect(jsonPath("$.scheduledDate").value(nullValue()))
                .andExpect(jsonPath("$.folderId").value(folderId))
                .andExpect(jsonPath("$.endsAt").value(deadline));

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-01T00:00:00Z")
                        .param("to", "2026-08-01T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id",
                        org.hamcrest.Matchers.not(hasItem(eventA.getId().toString()))));

        mvc.perform(get("/api/calendar-items/library").with(user("a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id").value(hasItem(eventA.getId().toString())));

        mvc.perform(patch("/api/calendar-items/IMPORTED_EVENT/" + eventA.getId() + "/placement")
                        .with(user("b@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"scheduledDate\":\"2026-07-25\",\"folderId\":null,\"displayOrder\":0}"))
                .andExpect(status().isNotFound());

        mvc.perform(patch("/api/calendar-items/IMPORTED_EVENT/" + eventA.getId() + "/placement")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"scheduledDate\":\"2026-07-25\",\"folderId\":null,\"displayOrder\":0}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.inLibrary").value(false))
                .andExpect(jsonPath("$.scheduledDate").value("2026-07-25"))
                .andExpect(jsonPath("$.startsAt").value("2026-07-25T01:00:00Z"))
                .andExpect(jsonPath("$.originalStartsAt").value(eventA.getStartsAt().toString()))
                .andExpect(jsonPath("$.endsAt").value(deadline));
    }

    @Test
    void scheduleAssignsAPlannedTimeWithoutChangingTheOriginalDeadline() throws Exception {
        String originalStart = eventA.getStartsAt().toString();
        String deadline = eventA.getEndsAt().toString();

        mvc.perform(patch("/api/calendar-items/IMPORTED_EVENT/" + eventA.getId() + "/schedule")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"plannedStartAt":"2026-07-23T01:30:00Z",
                                 "plannedEndAt":"2026-07-23T02:30:00Z"}
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.plannedStartAt").value("2026-07-23T01:30:00Z"))
                .andExpect(jsonPath("$.plannedEndAt").value("2026-07-23T02:30:00Z"))
                .andExpect(jsonPath("$.scheduledDate").value("2026-07-23"))
                .andExpect(jsonPath("$.startsAt").value("2026-07-23T01:00:00Z"))
                .andExpect(jsonPath("$.originalStartsAt").value(originalStart))
                .andExpect(jsonPath("$.endsAt").value(deadline));

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-22T15:00:00Z")
                        .param("to", "2026-07-23T15:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.id == '" + eventA.getId() + "')].plannedStartAt")
                        .value(hasItem("2026-07-23T01:30:00Z")));
    }

    @Test
    void scheduleCanMoveAcrossDaysAndClearWhileKeepingItsTodoDay() throws Exception {
        mvc.perform(patch("/api/calendar-items/IMPORTED_EVENT/" + eventA.getId() + "/schedule")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"plannedStartAt":"2026-07-23T01:30:00Z",
                                 "plannedEndAt":"2026-07-23T02:30:00Z"}
                                """))
                .andExpect(status().isOk());

        mvc.perform(patch("/api/calendar-items/IMPORTED_EVENT/" + eventA.getId() + "/schedule")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"plannedStartAt":"2026-07-24T05:00:00Z",
                                 "plannedEndAt":"2026-07-24T06:30:00Z"}
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.scheduledDate").value("2026-07-24"))
                .andExpect(jsonPath("$.plannedStartAt").value("2026-07-24T05:00:00Z"))
                .andExpect(jsonPath("$.plannedEndAt").value("2026-07-24T06:30:00Z"));

        mvc.perform(patch("/api/calendar-items/IMPORTED_EVENT/" + eventA.getId() + "/schedule")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"plannedStartAt\":null,\"plannedEndAt\":null}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.scheduledDate").value("2026-07-24"))
                .andExpect(jsonPath("$.plannedStartAt").value(nullValue()))
                .andExpect(jsonPath("$.plannedEndAt").value(nullValue()));
    }

    @Test
    void scheduleRejectsPartialReversedAndNonHalfHourPlans() throws Exception {
        String endpoint = "/api/calendar-items/IMPORTED_EVENT/" + eventA.getId() + "/schedule";

        mvc.perform(patch(endpoint).with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"plannedStartAt\":\"2026-07-23T01:30:00Z\",\"plannedEndAt\":null}"))
                .andExpect(status().isBadRequest());
        mvc.perform(patch(endpoint).with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"plannedStartAt":"2026-07-23T02:30:00Z",
                                 "plannedEndAt":"2026-07-23T01:30:00Z"}
                                """))
                .andExpect(status().isBadRequest());
        mvc.perform(patch(endpoint).with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"plannedStartAt":"2026-07-23T01:10:00Z",
                                 "plannedEndAt":"2026-07-23T02:10:00Z"}
                                """))
                .andExpect(status().isBadRequest());
    }

    @Test
    void folderContainingImportedEventMustBeEmptiedBeforeDeletion() throws Exception {
        String folderResponse = mvc.perform(post("/api/todo-folders")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"Imported lectures\"}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String folderId = new com.fasterxml.jackson.databind.ObjectMapper()
                .readTree(folderResponse).get("id").asText();

        mvc.perform(patch("/api/calendar-items/IMPORTED_EVENT/" + eventA.getId() + "/placement")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"scheduledDate":null,"folderId":"%s","displayOrder":0}
                                """.formatted(folderId)))
                .andExpect(status().isOk());

        mvc.perform(delete("/api/todo-folders/" + folderId)
                        .with(user("a@example.com")).with(csrf()))
                .andExpect(status().isConflict());

        mvc.perform(get("/api/todo-folders").with(user("a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id").value(hasItem(folderId)));
        mvc.perform(get("/api/calendar-items/library").with(user("a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.id == '" + eventA.getId() + "')].folderId")
                        .value(hasItem(folderId)));
    }

    @Test
    void createsAnIndependentTodoDirectlyInTheLibrary() throws Exception {
        String folderResponse = mvc.perform(post("/api/todo-folders")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"Physics\"}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String folderId = new com.fasterxml.jackson.databind.ObjectMapper()
                .readTree(folderResponse).get("id").asText();

        String response = mvc.perform(post("/api/todos/library")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"파동 복습","folderId":"%s","color":"#7C3AED"}
                                """.formatted(folderId)))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.title").value("파동 복습"))
                .andExpect(jsonPath("$.inLibrary").value(true))
                .andExpect(jsonPath("$.scheduledDate").value(nullValue()))
                .andExpect(jsonPath("$.folderId").value(folderId))
                .andReturn().getResponse().getContentAsString();
        String todoId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(response).get("id").asText();

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-01T00:00:00Z")
                        .param("to", "2026-08-01T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id", org.hamcrest.Matchers.not(hasItem(todoId))));
    }

    @Test
    void calendarShowsARangeItemOnlyOnItsStartDateAndKeepsItsDeadline() throws Exception {
        PersonalTodo ranged = todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userA, "기말 과제", null,
                Instant.parse("2026-07-20T00:00:00Z"), Instant.parse("2026-07-30T14:59:59Z"),
                false, false, null, "#2563EB", false, null, 0, Instant.now()));

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-20T00:00:00Z")
                        .param("to", "2026-07-21T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.id == '%s')].endsAt".formatted(ranged.getId()))
                        .value(hasItem("2026-07-30T14:59:59Z")));

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-21T00:00:00Z")
                        .param("to", "2026-07-22T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id", org.hamcrest.Matchers.not(hasItem(ranged.getId().toString()))));
    }

    @Test
    void allDayTodosNormalizeCreateAndTimedToAllDayRangesToSeoulBoundaries() throws Exception {
        mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"All-day create","dueAt":"2026-07-20T03:00:00Z",
                                 "endsAt":"2026-07-20T05:00:00Z","allDay":true}
                                """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.startsAt").value("2026-07-19T15:00:00Z"))
                .andExpect(jsonPath("$.endsAt").value("2026-07-20T15:00:00Z"));

        String timed = mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Timed to all-day","dueAt":"2026-07-20T03:00:00Z",
                                 "endsAt":"2026-07-20T05:00:00Z","allDay":false}
                                """))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String todoId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(timed).get("id").asText();

        mvc.perform(patch("/api/todos/" + todoId).with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"allDay\":true}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.startsAt").value("2026-07-19T15:00:00Z"))
                .andExpect(jsonPath("$.endsAt").value("2026-07-20T15:00:00Z"));
    }

    @Test
    void todoSubjectAppearsAsTheCourseLineAndCanReturnToTheDefaultLabel() throws Exception {
        String response = mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"중간고사 준비","subject":"자료구조",
                                 "dueAt":"2026-07-20","allDay":true}
                                """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.courseName").value("자료구조"))
                .andReturn().getResponse().getContentAsString();
        String todoId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(response).get("id").asText();

        mvc.perform(patch("/api/todos/" + todoId).with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"subject\":null}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.courseName").value("미분류•기타"));
    }

    @Test
    void todoAcceptsAnySixDigitHexColorAndRejectsInvalidRanges() throws Exception {
        mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Custom color","dueAt":"2026-07-20T03:00:00Z",
                                 "allDay":false,"color":"#123456"}
                                """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.color").value("#123456"));

        mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Invalid range","dueAt":"2026-07-20T03:00:00Z",
                                 "endsAt":"2026-07-20T02:00:00Z","allDay":false}
                                """))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_TODO_RANGE"));
    }

    @Test
    void foldersAreUserOwnedAndDeletingOneDeletesItsTodos() throws Exception {
        String folderResponse = mvc.perform(post("/api/todo-folders")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"School\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.name").value("School"))
                .andExpect(jsonPath("$.collapsed").value(false))
                .andReturn().getResponse().getContentAsString();
        String folderId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(folderResponse).get("id").asText();

        String todoResponse = mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Folder todo","dueAt":"2026-07-20T03:00:00Z","allDay":false,
                                 "folderId":"%s","displayOrder":2}
                                """.formatted(folderId)))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.folderId").value(folderId))
                .andExpect(jsonPath("$.folderName").value("School"))
                .andReturn().getResponse().getContentAsString();
        String todoId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(todoResponse).get("id").asText();
        String movedTodoResponse = mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Moved into folder","dueAt":"2026-07-21T03:00:00Z","allDay":false}
                                """))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        String movedTodoId = new com.fasterxml.jackson.databind.ObjectMapper()
                .readTree(movedTodoResponse).get("id").asText();
        mvc.perform(patch("/api/calendar-items/PERSONAL_TODO/" + movedTodoId + "/placement")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"scheduledDate":null,"folderId":"%s","displayOrder":1}
                                """.formatted(folderId)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.folderId").value(folderId));

        String movedOutResponse = mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"title":"Moved out before deletion","dueAt":"2026-07-22T03:00:00Z",
                                 "allDay":false,"folderId":"%s"}
                                """.formatted(folderId)))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        String movedOutId = new com.fasterxml.jackson.databind.ObjectMapper()
                .readTree(movedOutResponse).get("id").asText();
        mvc.perform(patch("/api/calendar-items/PERSONAL_TODO/" + movedOutId + "/placement")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"scheduledDate":"2026-07-23","folderId":null,"displayOrder":0}
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.folderId").value(nullValue()));

        mvc.perform(patch("/api/todo-folders/" + folderId)
                        .with(user("b@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"Stolen\",\"collapsed\":true}"))
                .andExpect(status().isNotFound());

        mvc.perform(get("/api/todo-folders").with(user("b@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$").isEmpty());

        mvc.perform(patch("/api/todo-folders/" + folderId)
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"Classes\",\"collapsed\":true}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.name").value("Classes"))
                .andExpect(jsonPath("$.collapsed").value(true));

        mvc.perform(delete("/api/todo-folders/" + folderId)
                        .with(user("a@example.com")).with(csrf()))
                .andExpect(status().isNoContent());

        mvc.perform(get("/api/calendar-items").with(user("a@example.com"))
                        .param("from", "2026-07-01T00:00:00Z")
                        .param("to", "2026-08-01T00:00:00Z"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.id == '" + todoId + "')]").isEmpty())
                .andExpect(jsonPath("$[?(@.id == '" + movedTodoId + "')]").isEmpty())
                .andExpect(jsonPath("$[?(@.id == '" + movedOutId + "')].title")
                        .value(hasItem("Moved out before deletion")));
    }

    @Test
    void folderOrderCanBeRearrangedAndPersistsPerUser() throws Exception {
        var mapper = new com.fasterxml.jackson.databind.ObjectMapper();
        String first = mvc.perform(post("/api/todo-folders")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"First\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.displayOrder").value(0))
                .andReturn().getResponse().getContentAsString();
        String second = mvc.perform(post("/api/todo-folders")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"Second\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.displayOrder").value(1))
                .andReturn().getResponse().getContentAsString();
        String firstId = mapper.readTree(first).get("id").asText();
        String secondId = mapper.readTree(second).get("id").asText();

        mvc.perform(post("/api/todo-folders/reorder")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"folderIds\":[\"" + secondId + "\",\"" + firstId + "\"]}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].id").value(secondId))
                .andExpect(jsonPath("$[0].displayOrder").value(0))
                .andExpect(jsonPath("$[1].id").value(firstId))
                .andExpect(jsonPath("$[1].displayOrder").value(1));

        mvc.perform(get("/api/todo-folders").with(user("a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].id").value(secondId))
                .andExpect(jsonPath("$[1].id").value(firstId));

        mvc.perform(delete("/api/todo-folders/" + secondId)
                        .with(user("a@example.com")).with(csrf()))
                .andExpect(status().isNoContent());
        mvc.perform(post("/api/todo-folders")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"Third\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.displayOrder").value(2));

        mvc.perform(post("/api/todo-folders/reorder")
                        .with(user("b@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"folderIds\":[\"" + firstId + "\"]}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void todoUpdateCanMoveFoldersAndChangeImportantOrderRangeAndColor() throws Exception {
        String ownFolder = mvc.perform(post("/api/todo-folders")
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"Personal\"}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String ownFolderId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(ownFolder).get("id").asText();
        String foreignFolder = mvc.perform(post("/api/todo-folders")
                        .with(user("b@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"name\":\"Private\"}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String foreignFolderId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(foreignFolder).get("id").asText();

        String response = mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"Move me\",\"dueAt\":\"2026-07-20T03:00:00Z\",\"allDay\":false}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        String todoId = new com.fasterxml.jackson.databind.ObjectMapper().readTree(response).get("id").asText();

        mvc.perform(patch("/api/todos/" + todoId).with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("""
                                {"endsAt":"2026-07-20T05:00:00Z","folderId":"%s","color":"#DC2626",
                                 "important":true,"displayOrder":7}
                                """.formatted(ownFolderId)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.endsAt").value("2026-07-20T05:00:00Z"))
                .andExpect(jsonPath("$.folderId").value(ownFolderId))
                .andExpect(jsonPath("$.color").value("#DC2626"))
                .andExpect(jsonPath("$.important").value(true))
                .andExpect(jsonPath("$.displayOrder").value(0));

        mvc.perform(patch("/api/todos/" + todoId).with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"folderId\":\"" + foreignFolderId + "\"}"))
                .andExpect(status().isNotFound());
    }

    @Test
    void coursesAreScopedAndColorMustBeSixDigitHex() throws Exception {
        mvc.perform(get("/api/courses").with(user("a@example.com")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].name").value("Algorithms"))
                .andExpect(jsonPath("$[1]").doesNotExist());

        mvc.perform(patch("/api/courses/" + courseA.getId())
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"color\":\"blue\"}"))
                .andExpect(status().isBadRequest());
        mvc.perform(patch("/api/courses/" + courseA.getId())
                        .with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON).content("{\"color\":\"#A1B2C3\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.color").value("#A1B2C3"));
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

    private ImportedEvent event(UUID userId, Course course, String uid, String title, String start) {
        Instant startsAt = Instant.parse(start);
        return new ImportedEvent(UUID.randomUUID(), userId, course.getId(), uid, title, "description",
                startsAt, startsAt.plusSeconds(3600), false, null,
                ImportedEvent.SourceStatus.ACTIVE, null, Instant.now());
    }

    private void createTodo(String title, String dueAt, boolean allDay) throws Exception {
        mvc.perform(post("/api/todos").with(user("a@example.com")).with(csrf())
                        .contentType(APPLICATION_JSON)
                        .content("{\"title\":\"" + title + "\",\"dueAt\":\"" + dueAt + "\",\"allDay\":" + allDay + "}"))
                .andExpect(status().isCreated());
    }
}
