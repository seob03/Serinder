package com.serinder.todo;

import com.serinder.calendar.CalendarItemResponse;
import com.serinder.calendar.CalendarItemService;
import com.serinder.common.ResourceNotFoundException;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeParseException;
import java.util.Comparator;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class TodoService {
    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private final TodoRepository todos;
    private final TodoDeletionService deletionService;

    TodoService(
            TodoRepository todos,
            TodoDeletionService deletionService) {
        this.todos = todos;
        this.deletionService = deletionService;
    }

    @Transactional
    public CalendarItemResponse create(
            UUID userId,
            String title,
            String subject,
            String dueAt,
            String endsAt,
            boolean allDay,
            String color,
            boolean important) {
        Instant now = Instant.now();
        Instant parsedDueAt = parseAt(dueAt, allDay, "dueAt");
        Instant parsedEndsAt = endsAt == null ? null : parseAt(endsAt, allDay, "endsAt");
        if (allDay) {
            AllDayRange range = normalizeAllDayRange(parsedDueAt, parsedEndsAt);
            parsedDueAt = range.startsAt();
            parsedEndsAt = range.endsAt();
        }
        validateRange(parsedDueAt, parsedEndsAt);
        int displayOrder = todos.findNextDisplayOrderByUserId(userId);
        PersonalTodo todo = todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userId, title, normalizeSubject(subject), parsedDueAt, parsedEndsAt, allDay,
                false, null, TodoColorPalette.require(color), important, displayOrder, now));
        return CalendarItemService.todo(todo);
    }

    @Transactional
    public CalendarItemResponse update(
            UUID userId, UUID todoId, String title, String subject, boolean subjectPresent,
            String dueAt, String endsAt, boolean endsAtPresent, Boolean allDay, Boolean completed,
            String color, Boolean important) {
        PersonalTodo todo = require(userId, todoId);
        boolean targetAllDay = allDay == null ? todo.isAllDay() : allDay;
        Instant parsedDueAt = dueAt == null ? null : parseAt(dueAt, targetAllDay, "dueAt");
        Instant parsedEndsAt = endsAt == null ? null : parseAt(endsAt, targetAllDay, "endsAt");
        String normalizedColor = color == null ? null : TodoColorPalette.require(color);
        Instant resultingDueAt = parsedDueAt == null ? todo.getDueAt() : parsedDueAt;
        Instant resultingEndsAt = endsAtPresent ? parsedEndsAt : todo.getEndsAt();
        if (targetAllDay) {
            AllDayRange range = normalizeAllDayRange(resultingDueAt, resultingEndsAt);
            resultingDueAt = range.startsAt();
            resultingEndsAt = range.endsAt();
        }
        validateRange(resultingDueAt, resultingEndsAt);
        boolean normalizeAllDay = targetAllDay;
        if (todo.getRecurringScheduleId() != null
                && (title != null || subjectPresent || dueAt != null || endsAtPresent || allDay != null
                || color != null || important != null)) {
            todo.markDetached(Instant.now());
        }
        todo.update(title, normalizeSubject(subject), subjectPresent,
                normalizeAllDay ? resultingDueAt : parsedDueAt,
                normalizeAllDay ? resultingEndsAt : parsedEndsAt, endsAtPresent || (normalizeAllDay && resultingEndsAt != null),
                allDay, completed, normalizedColor, important, Instant.now());
        return CalendarItemService.todo(todos.saveAndFlush(todo));
    }

    @Transactional
    public void delete(UUID userId, UUID todoId) {
        PersonalTodo todo = require(userId, todoId);
        deletionService.delete(userId, todo);
    }

    @Transactional(readOnly = true)
    public List<CalendarItemResponse> library(UUID userId) {
        return todos.findByUserId(userId).stream()
                .sorted(Comparator.comparingInt(PersonalTodo::getDisplayOrder)
                        .thenComparing(PersonalTodo::getTitle)
                        .thenComparing(PersonalTodo::getId))
                .map(CalendarItemService::todo)
                .toList();
    }

    private PersonalTodo require(UUID userId, UUID todoId) {
        return todos.findByIdAndUserId(todoId, userId).orElseThrow(ResourceNotFoundException::new);
    }

    private String normalizeSubject(String subject) {
        if (subject == null || subject.isBlank()) return null;
        return subject.trim();
    }

    private Instant parseAt(String value, boolean allDay, String fieldName) {
        try {
            if (allDay && value.matches("\\d{4}-\\d{2}-\\d{2}")) {
                return LocalDate.parse(value).atStartOfDay(SEOUL).toInstant();
            }
            return Instant.parse(value);
        } catch (DateTimeParseException exception) {
            throw new com.serinder.common.RequestValidationException(
                    "VALIDATION_ERROR", fieldName + " must be an instant or an all-day date");
        }
    }

    private void validateRange(Instant startsAt, Instant endsAt) {
        if (endsAt != null && !endsAt.isAfter(startsAt)) {
            throw new com.serinder.common.RequestValidationException(
                    "INVALID_TODO_RANGE", "endsAt must be after dueAt");
        }
    }

    private AllDayRange normalizeAllDayRange(Instant startsAt, Instant endsAt) {
        LocalDate startDate = startsAt.atZone(SEOUL).toLocalDate();
        Instant normalizedStart = startDate.atStartOfDay(SEOUL).toInstant();
        if (endsAt == null) return new AllDayRange(normalizedStart, null);
        LocalDate endDate = endsAt.atZone(SEOUL).toLocalDate();
        if (!endDate.isAfter(startDate)) endDate = startDate.plusDays(1);
        return new AllDayRange(normalizedStart, endDate.atStartOfDay(SEOUL).toInstant());
    }

    private record AllDayRange(Instant startsAt, Instant endsAt) {}
}
