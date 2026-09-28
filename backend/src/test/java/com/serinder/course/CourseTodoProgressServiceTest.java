package com.serinder.course;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.when;

import com.serinder.event.EventRepository;
import com.serinder.event.EventState;
import com.serinder.event.EventStateRepository;
import com.serinder.event.ImportedEvent;
import com.serinder.todo.PersonalTodo;
import com.serinder.todo.TodoRepository;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

@ExtendWith(MockitoExtension.class)
class CourseTodoProgressServiceTest {
    @Mock CourseRepository courses;
    @Mock EventRepository events;
    @Mock EventStateRepository states;
    @Mock TodoRepository todos;

    private CourseTodoProgressService service;
    private UUID userId;
    private Instant now;

    @BeforeEach
    void setUp() {
        service = new CourseTodoProgressService(courses, events, states, todos);
        userId = UUID.randomUUID();
        now = Instant.parse("2026-09-28T00:00:00Z");
    }

    @Test
    void combinesImportedEventsAndPersonalTodosWithTheSameCourseName() {
        Course course = course("현대예술의이해");
        ImportedEvent completedEvent = event(course, "1강");
        ImportedEvent pendingEvent = event(course, "2강");
        EventState completed = new EventState(
                UUID.randomUUID(), userId, completedEvent.getId(), true, now, now);
        PersonalTodo personal = todo("복습", "  현대예술의이해  ", true);
        when(courses.findAllByUserIdOrderByNameAsc(userId)).thenReturn(List.of(course));
        when(events.findByUserIdAndSourceStatus(userId, ImportedEvent.SourceStatus.ACTIVE))
                .thenReturn(List.of(completedEvent, pendingEvent));
        when(states.findByUserIdAndEventIdIn(
                userId, List.of(completedEvent.getId(), pendingEvent.getId())))
                .thenReturn(List.of(completed));
        when(todos.findByUserId(userId)).thenReturn(List.of(personal));

        List<CourseTodoProgressResponse> result = service.all(userId, now);

        assertThat(result).containsExactly(new CourseTodoProgressResponse(
                course.getId(), "현대예술의이해", 3, 2, 66.7));
    }

    @Test
    void includesPersonalTodoCourseNamesAndIgnoresUnclassifiedTodos() {
        when(courses.findAllByUserIdOrderByNameAsc(userId)).thenReturn(List.of());
        when(events.findByUserIdAndSourceStatus(userId, ImportedEvent.SourceStatus.ACTIVE))
                .thenReturn(List.of());
        when(todos.findByUserId(userId)).thenReturn(List.of(
                todo("과제", "컴퓨터네트워크", false),
                todo("복습", "컴퓨터네트워크", true),
                todo("장보기", null, false),
                todo("정리", "미분류•기타", true)));

        List<CourseTodoProgressResponse> result = service.all(userId, now);

        assertThat(result).containsExactly(new CourseTodoProgressResponse(
                null, "컴퓨터네트워크", 2, 1, 50.0));
    }

    @Test
    void includesOnlyCurrentlyRelevantImportedAndPersonalTodos() {
        Course course = course("동양고전강독2");
        ImportedEvent openLecture = event(
                course, "4주차 강의",
                Instant.parse("2026-09-28T00:00:00Z"),
                Instant.parse("2026-10-03T14:59:00Z"));
        ImportedEvent futureLecture = event(
                course, "7주차 강의",
                Instant.parse("2026-10-12T00:00:00Z"),
                Instant.parse("2026-10-17T14:59:00Z"));
        ImportedEvent overdueLecture = event(
                course, "3주차 강의",
                Instant.parse("2026-09-14T00:00:00Z"),
                Instant.parse("2026-09-19T14:59:00Z"));
        ImportedEvent completedOldLecture = event(
                course, "2주차 강의",
                Instant.parse("2026-09-07T00:00:00Z"),
                Instant.parse("2026-09-12T14:59:00Z"));
        EventState completedOld = new EventState(
                UUID.randomUUID(), userId, completedOldLecture.getId(), true, now, now);
        when(courses.findAllByUserIdOrderByNameAsc(userId)).thenReturn(List.of(course));
        when(events.findByUserIdAndSourceStatus(userId, ImportedEvent.SourceStatus.ACTIVE))
                .thenReturn(List.of(openLecture, futureLecture, overdueLecture, completedOldLecture));
        when(states.findByUserIdAndEventIdIn(userId, List.of(
                openLecture.getId(), futureLecture.getId(), overdueLecture.getId(),
                completedOldLecture.getId())))
                .thenReturn(List.of(completedOld));
        when(todos.findByUserId(userId)).thenReturn(List.of(
                todo("이번 주 과제", "동양고전강독2", false,
                        Instant.parse("2026-10-02T14:59:00Z")),
                todo("다음 주 과제", "동양고전강독2", false,
                        Instant.parse("2026-10-09T14:59:00Z")),
                todo("지난 미완료 과제", "동양고전강독2", false,
                        Instant.parse("2026-09-20T14:59:00Z")),
                todo("지난 완료 과제", "동양고전강독2", true,
                        Instant.parse("2026-09-20T14:59:00Z"))));

        List<CourseTodoProgressResponse> result = service.all(
                userId, Instant.parse("2026-09-30T03:00:00Z"));

        assertThat(result).containsExactly(new CourseTodoProgressResponse(
                course.getId(), "동양고전강독2", 4, 0, 0.0));
    }

    private Course course(String name) {
        return new Course(
                UUID.randomUUID(), userId, name, name.toLowerCase(), "#2563EB", now);
    }

    private ImportedEvent event(Course course, String title) {
        return event(course, title, now, null);
    }

    private ImportedEvent event(
            Course course, String title, Instant startsAt, Instant endsAt) {
        return new ImportedEvent(
                UUID.randomUUID(), userId, course.getId(), UUID.randomUUID().toString(),
                title, null, startsAt, endsAt, true, null,
                ImportedEvent.SourceStatus.ACTIVE, UUID.randomUUID(), now);
    }

    private PersonalTodo todo(String title, String subject, boolean completed) {
        return todo(title, subject, completed, now);
    }

    private PersonalTodo todo(
            String title, String subject, boolean completed, Instant dueAt) {
        return new PersonalTodo(
                UUID.randomUUID(), userId, title, subject, dueAt, null, true, completed,
                completed ? now : null, "#2563EB", false, 0, now);
    }
}
