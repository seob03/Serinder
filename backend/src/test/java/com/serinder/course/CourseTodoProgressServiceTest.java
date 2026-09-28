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
        ImportedEvent completedEvent = event(course, "1강", ImportedEvent.SourceStatus.ACTIVE);
        ImportedEvent pendingEvent = event(course, "2강", ImportedEvent.SourceStatus.ACTIVE);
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

        List<CourseTodoProgressResponse> result = service.all(userId);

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

        List<CourseTodoProgressResponse> result = service.all(userId);

        assertThat(result).containsExactly(new CourseTodoProgressResponse(
                null, "컴퓨터네트워크", 2, 1, 50.0));
    }

    private Course course(String name) {
        return new Course(
                UUID.randomUUID(), userId, name, name.toLowerCase(), "#2563EB", now);
    }

    private ImportedEvent event(
            Course course, String title, ImportedEvent.SourceStatus status) {
        return new ImportedEvent(
                UUID.randomUUID(), userId, course.getId(), UUID.randomUUID().toString(),
                title, null, now, null, true, null, status, UUID.randomUUID(), now);
    }

    private PersonalTodo todo(String title, String subject, boolean completed) {
        return new PersonalTodo(
                UUID.randomUUID(), userId, title, subject, now, null, true, completed,
                completed ? now : null, "#2563EB", false, 0, now);
    }
}
