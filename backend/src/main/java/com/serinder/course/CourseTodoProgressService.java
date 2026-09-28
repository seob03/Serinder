package com.serinder.course;

import com.serinder.event.EventRepository;
import com.serinder.event.EventState;
import com.serinder.event.EventStateRepository;
import com.serinder.event.ImportedEvent;
import com.serinder.todo.PersonalTodo;
import com.serinder.todo.TodoRepository;
import java.time.DayOfWeek;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class CourseTodoProgressService {
    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private static final Set<String> UNCLASSIFIED = Set.of(
            "미분류", "미분류•기타", "미분류·기타", "미분류/기타");

    private final CourseRepository courses;
    private final EventRepository events;
    private final EventStateRepository states;
    private final TodoRepository todos;

    CourseTodoProgressService(
            CourseRepository courses,
            EventRepository events,
            EventStateRepository states,
            TodoRepository todos) {
        this.courses = courses;
        this.events = events;
        this.states = states;
        this.todos = todos;
    }

    @Transactional(readOnly = true)
    public List<CourseTodoProgressResponse> all(UUID userId) {
        return all(userId, Instant.now());
    }

    List<CourseTodoProgressResponse> all(UUID userId, Instant now) {
        LocalDate today = now.atZone(SEOUL).toLocalDate();
        LocalDate weekStartDate = today.with(DayOfWeek.MONDAY);
        Instant weekStart = weekStartDate.atStartOfDay(SEOUL).toInstant();
        Instant weekEnd = weekStartDate.plusDays(7).atStartOfDay(SEOUL).toInstant();
        List<Course> knownCourses = courses.findAllByUserIdOrderByNameAsc(userId);
        Map<UUID, Course> coursesById = knownCourses.stream()
                .collect(Collectors.toMap(Course::getId, course -> course));
        Map<String, Course> coursesByName = knownCourses.stream()
                .collect(Collectors.toMap(
                        course -> normalize(course.getName()),
                        course -> course,
                        (first, ignored) -> first,
                        LinkedHashMap::new));
        Map<String, Progress> progressByCourse = new HashMap<>();

        List<ImportedEvent> imported = events.findByUserIdAndSourceStatus(
                userId, ImportedEvent.SourceStatus.ACTIVE);
        List<UUID> eventIds = imported.stream().map(ImportedEvent::getId).toList();
        Set<UUID> completedEventIds = eventIds.isEmpty()
                ? Set.of()
                : states.findByUserIdAndEventIdIn(userId, eventIds).stream()
                        .filter(EventState::isCompleted)
                        .map(EventState::getEventId)
                        .collect(Collectors.toSet());
        for (ImportedEvent event : imported) {
            Course course = coursesById.get(event.getCourseId());
            if (course == null) continue;
            boolean completed = completedEventIds.contains(event.getId());
            if (!isRelevant(event, completed, now, weekStart, weekEnd)) continue;
            progress(progressByCourse, course.getName(), course)
                    .add(completed);
        }

        for (PersonalTodo todo : todos.findByUserId(userId)) {
            String subject = courseSubject(todo.getSubject());
            if (subject == null || !isRelevant(todo, now, weekStart, weekEnd)) continue;
            Course course = coursesByName.get(normalize(subject));
            String displayName = course == null ? subject : course.getName();
            progress(progressByCourse, displayName, course).add(todo.isCompleted());
        }

        return progressByCourse.values().stream()
                .map(Progress::response)
                .sorted((left, right) -> left.courseName().compareToIgnoreCase(right.courseName()))
                .toList();
    }

    private static boolean isRelevant(
            ImportedEvent event, boolean completed, Instant now, Instant weekStart, Instant weekEnd) {
        Instant deadline = event.getEndsAt() == null ? event.getStartsAt() : event.getEndsAt();
        boolean openNow = !event.getStartsAt().isAfter(now)
                && event.getEndsAt() != null
                && event.getEndsAt().isAfter(now);
        return openNow
                || isInWeek(deadline, weekStart, weekEnd)
                || (!completed && !deadline.isAfter(now));
    }

    private static boolean isRelevant(
            PersonalTodo todo, Instant now, Instant weekStart, Instant weekEnd) {
        Instant deadline = todo.getEndsAt() == null ? todo.getDueAt() : todo.getEndsAt();
        return isInWeek(todo.getDueAt(), weekStart, weekEnd)
                || (!todo.isCompleted() && !deadline.isAfter(now));
    }

    private static boolean isInWeek(Instant instant, Instant weekStart, Instant weekEnd) {
        return !instant.isBefore(weekStart) && instant.isBefore(weekEnd);
    }

    private static Progress progress(
            Map<String, Progress> progressByCourse, String name, Course course) {
        String key = normalize(name);
        return progressByCourse.computeIfAbsent(
                key, ignored -> new Progress(course == null ? null : course.getId(), name));
    }

    private static String courseSubject(String subject) {
        if (subject == null || subject.isBlank()) return null;
        String displayName = subject.strip().replaceAll("\\s+", " ");
        return UNCLASSIFIED.contains(displayName) ? null : displayName;
    }

    private static String normalize(String value) {
        return value.strip().replaceAll("\\s+", " ").toLowerCase(Locale.ROOT);
    }

    private static final class Progress {
        private final UUID courseId;
        private final String courseName;
        private int totalCount;
        private int completedCount;

        private Progress(UUID courseId, String courseName) {
            this.courseId = courseId;
            this.courseName = courseName;
        }

        private void add(boolean completed) {
            totalCount += 1;
            if (completed) completedCount += 1;
        }

        private CourseTodoProgressResponse response() {
            double rate = totalCount == 0
                    ? 0
                    : Math.round(completedCount * 1000.0 / totalCount) / 10.0;
            return new CourseTodoProgressResponse(
                    courseId, courseName, totalCount, completedCount, rate);
        }
    }
}
