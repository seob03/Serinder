package com.serinder.todo;

import com.serinder.calendar.CalendarItemResponse;
import com.serinder.calendar.CalendarItemService;
import com.serinder.common.ResourceNotFoundException;
import java.time.Instant;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class TodoService {
    private final TodoRepository todos;

    TodoService(TodoRepository todos) { this.todos = todos; }

    @Transactional
    public CalendarItemResponse create(UUID userId, String title, String note, Instant dueAt, boolean allDay) {
        Instant now = Instant.now();
        return CalendarItemService.todo(todos.saveAndFlush(new PersonalTodo(
                UUID.randomUUID(), userId, title, note, dueAt, allDay, false, null, now)));
    }

    @Transactional
    public CalendarItemResponse update(
            UUID userId, UUID todoId, String title, String note, Instant dueAt, Boolean allDay, Boolean completed) {
        PersonalTodo todo = require(userId, todoId);
        todo.update(title, note, dueAt, allDay, completed, Instant.now());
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
}
