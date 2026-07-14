package com.serinder.todo;

import com.serinder.calendar.CalendarItemResponse;
import com.serinder.calendar.CalendarItemService;
import com.serinder.common.ResourceNotFoundException;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeParseException;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class TodoService {
    private final TodoRepository todos;

    TodoService(TodoRepository todos) { this.todos = todos; }

    @Transactional
    public CalendarItemResponse create(UUID userId, String title, String note, String dueAt, boolean allDay) {
        Instant now = Instant.now();
        return CalendarItemService.todo(todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userId, title, note, parseDueAt(dueAt, allDay), allDay, false, null, now)));
    }

    @Transactional
    public CalendarItemResponse update(
            UUID userId, UUID todoId, String title, String note, boolean notePresent,
            String dueAt, Boolean allDay, Boolean completed) {
        PersonalTodo todo = require(userId, todoId);
        boolean targetAllDay = allDay == null ? todo.isAllDay() : allDay;
        Instant parsedDueAt = dueAt == null ? null : parseDueAt(dueAt, targetAllDay);
        todo.update(title, note, notePresent, parsedDueAt, allDay, completed, Instant.now());
        return CalendarItemService.todo(todos.saveAndFlush(todo));
    }

    @Transactional
    public void delete(UUID userId, UUID todoId) {
        require(userId, todoId);
        todos.deleteByIdAndUserId(todoId, userId);
    }

    private PersonalTodo require(UUID userId, UUID todoId) {
        return todos.findByIdAndUserId(todoId, userId).orElseThrow(ResourceNotFoundException::new);
    }

    private Instant parseDueAt(String value, boolean allDay) {
        try {
            if (allDay && value.matches("\\d{4}-\\d{2}-\\d{2}")) {
                return LocalDate.parse(value).atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();
            }
            return Instant.parse(value);
        } catch (DateTimeParseException exception) {
            throw new com.serinder.common.RequestValidationException(
                    "VALIDATION_ERROR", "dueAt must be an instant or an all-day date");
        }
    }
}
