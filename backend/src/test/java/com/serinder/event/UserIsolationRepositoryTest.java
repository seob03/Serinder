package com.serinder.event;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.serinder.calendarimport.ImportHistory;
import com.serinder.calendarimport.ImportHistoryRepository;
import com.serinder.course.Course;
import com.serinder.course.CourseRepository;
import com.serinder.todo.PersonalTodo;
import com.serinder.todo.TodoRepository;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.boot.test.autoconfigure.orm.jpa.DataJpaTest;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@DataJpaTest(properties = {
        "spring.jpa.hibernate.ddl-auto=validate",
        "spring.flyway.enabled=true"
})
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
class UserIsolationRepositoryTest {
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

    @Autowired CourseRepository courses;
    @Autowired EventRepository events;
    @Autowired EventStateRepository eventStates;
    @Autowired TodoRepository todos;
    @Autowired ImportHistoryRepository importHistories;
    @Autowired JdbcTemplate jdbc;

    private UUID userA;
    private UUID userB;
    private Course courseA;
    private Course courseB;
    private ImportHistory importA;
    private ImportHistory importB;

    @BeforeEach
    void createUsersAndParents() {
        userA = insertUser("student-a@example.com");
        userB = insertUser("student-b@example.com");
        Instant now = Instant.parse("2026-07-14T00:00:00Z");
        courseA = courses.save(new Course(
                UUID.randomUUID(), userA, "Algorithms", "algorithms", "#2563EB", now));
        courseB = courses.save(new Course(
                UUID.randomUUID(), userB, "Algorithms", "algorithms", "#DC2626", now));
        importA = importHistories.save(new ImportHistory(
                UUID.randomUUID(), userA, "a.ics", ImportHistory.Status.PROCESSING, now));
        importB = importHistories.save(new ImportHistory(
                UUID.randomUUID(), userB, "b.ics", ImportHistory.Status.PROCESSING, now));
    }

    @Test
    void sameSourceUidIsUniquePerUserButAllowedAcrossUsers() {
        ImportedEvent first = events.saveAndFlush(event(userA, courseA, importA, "shared-uid"));

        assertThat(events.findByIdAndUserId(first.getId(), userB)).isEmpty();
        assertThatCode(() -> events.saveAndFlush(event(userB, courseB, importB, "shared-uid")))
                .doesNotThrowAnyException();
        assertThatThrownBy(() -> events.saveAndFlush(event(userA, courseA, importA, "shared-uid")))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void normalizedCourseNameIsUniquePerUserButAllowedAcrossUsers() {
        assertThat(courses.findByIdAndUserId(courseA.getId(), userB)).isEmpty();
        assertThat(courses.findByUserIdAndNormalizedName(userB, "algorithms"))
                .contains(courseB);
        assertThatThrownBy(() -> courses.saveAndFlush(new Course(
                UUID.randomUUID(), userA, "ALGORITHMS", "algorithms", "#16A34A", Instant.now())))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void eventStateIsUniquePerUserAndEvent() {
        ImportedEvent event = events.saveAndFlush(event(userA, courseA, importA, "state-uid"));
        EventState first = eventStates.saveAndFlush(new EventState(
                UUID.randomUUID(), userA, event.getId(), false, null, null, Instant.now()));

        assertThat(eventStates.findByIdAndUserId(first.getId(), userB)).isEmpty();
        assertThat(eventStates.findByUserIdAndEventId(userA, event.getId())).contains(first);
        assertThatThrownBy(() -> eventStates.saveAndFlush(new EventState(
                UUID.randomUUID(), userA, event.getId(), true, Instant.now(), "done", Instant.now())))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void eventAndTodoRangeQueriesAreScopedToUser() {
        Instant startsAt = Instant.parse("2026-07-20T01:00:00Z");
        ImportedEvent eventA = events.save(event(userA, courseA, importA, "range-a", startsAt));
        events.save(event(userB, courseB, importB, "range-b", startsAt));
        PersonalTodo todoA = todos.save(new PersonalTodo(
                UUID.randomUUID(), userA, "Read chapter", null, startsAt, false, false, null, Instant.now()));
        todos.save(new PersonalTodo(
                UUID.randomUUID(), userB, "Private task", null, startsAt, false, false, null, Instant.now()));

        Instant from = Instant.parse("2026-07-01T00:00:00Z");
        Instant to = Instant.parse("2026-08-01T00:00:00Z");
        assertThat(events.findByUserIdAndStartsAtGreaterThanEqualAndStartsAtLessThan(userA, from, to))
                .containsExactly(eventA);
        assertThat(todos.findByUserIdAndDueAtGreaterThanEqualAndDueAtLessThan(userA, from, to))
                .containsExactly(todoA);
        assertThat(todos.findByIdAndUserId(todoA.getId(), userB)).isEmpty();
    }

    @Test
    void importHistoryLookupIsScopedToUser() {
        assertThat(importHistories.findByIdAndUserId(importA.getId(), userA)).contains(importA);
        assertThat(importHistories.findByIdAndUserId(importA.getId(), userB)).isEmpty();
    }

    @Test
    void eventCannotReferenceAnotherUsersCourse() {
        assertThatThrownBy(() -> events.saveAndFlush(
                event(userA, courseB, importA, "cross-owner-course")))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void eventCannotReferenceAnotherUsersImportHistory() {
        assertThatThrownBy(() -> events.saveAndFlush(
                event(userA, courseA, importB, "cross-owner-import")))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void eventStateCannotReferenceAnotherUsersEvent() {
        ImportedEvent event = events.saveAndFlush(event(userA, courseA, importA, "cross-owner-state"));

        assertThatThrownBy(() -> eventStates.saveAndFlush(new EventState(
                UUID.randomUUID(), userB, event.getId(), false, null, null, Instant.now())))
                .isInstanceOf(DataIntegrityViolationException.class);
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

    private ImportedEvent event(
            UUID userId, Course course, ImportHistory history, String sourceUid) {
        return event(userId, course, history, sourceUid, Instant.parse("2026-07-20T01:00:00Z"));
    }

    private ImportedEvent event(
            UUID userId, Course course, ImportHistory history, String sourceUid, Instant startsAt) {
        return new ImportedEvent(
                UUID.randomUUID(), userId, course.getId(), sourceUid, "Lecture", null,
                startsAt, startsAt.plusSeconds(3600), false, null,
                ImportedEvent.SourceStatus.ACTIVE, history.getId(), Instant.now());
    }
}
