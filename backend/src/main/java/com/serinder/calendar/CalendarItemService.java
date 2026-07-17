package com.serinder.calendar;

import com.serinder.common.RequestValidationException;
import com.serinder.course.Course;
import com.serinder.course.CourseRepository;
import com.serinder.event.EventRepository;
import com.serinder.event.EventState;
import com.serinder.event.EventStateRepository;
import com.serinder.event.ImportedEvent;
import com.serinder.todo.PersonalTodo;
import com.serinder.todo.TodoRepository;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class CalendarItemService {
    private final EventRepository events;
    private final EventStateRepository states;
    private final TodoRepository todos;
    private final CourseRepository courses;

    CalendarItemService(EventRepository events, EventStateRepository states, TodoRepository todos, CourseRepository courses) {
        this.events = events;
        this.states = states;
        this.todos = todos;
        this.courses = courses;
    }

    @Transactional(readOnly = true)
    public List<CalendarItemResponse> items(
            UUID userId, Instant from, Instant to, Set<UUID> courseIds, boolean includeCompleted) {
        if (from == null || to == null || !from.isBefore(to)) {
            throw new RequestValidationException("INVALID_RANGE", "from must be before to");
        }
        List<CalendarItemResponse> result = new ArrayList<>();
        for (ImportedEvent event : events.findOverlappingCalendarRangeByUserId(userId, from, to)) {
            if (!courseIds.isEmpty() && !courseIds.contains(event.getCourseId())) continue;
            Course course = courses.findByIdAndUserId(event.getCourseId(), userId).orElseThrow();
            EventState state = states.findByUserIdAndEventId(userId, event.getId()).orElse(null);
            CalendarItemResponse response = event(event, course, state);
            if (includeCompleted || !response.completed()) result.add(response);
        }
        for (PersonalTodo todo : todos.findByUserIdAndDueAtGreaterThanEqualAndDueAtLessThan(userId, from, to)) {
            CalendarItemResponse response = todo(todo);
            if (includeCompleted || !response.completed()) result.add(response);
        }
        result.sort(Comparator.comparing((CalendarItemResponse item) -> !item.allDay())
                .thenComparing(CalendarItemResponse::startsAt)
                .thenComparing(CalendarItemResponse::title, String.CASE_INSENSITIVE_ORDER));
        return result;
    }

    public static CalendarItemResponse event(ImportedEvent event, Course course, EventState state) {
        return new CalendarItemResponse(
                "IMPORTED_EVENT", event.getId(), event.getSummary(), event.getStartsAt(), event.getEndsAt(),
                event.isAllDay(), state != null && state.isCompleted(), state == null ? null : state.getCompletedAt(),
                state == null ? null : state.getNote(), course.getColor(), course.getId(), course.getName());
    }

    public static CalendarItemResponse todo(PersonalTodo todo) {
        return new CalendarItemResponse(
                "PERSONAL_TODO", todo.getId(), todo.getTitle(), todo.getDueAt(), null, todo.isAllDay(),
                todo.isCompleted(), todo.getCompletedAt(), todo.getNote(), null, null, null);
    }
}
