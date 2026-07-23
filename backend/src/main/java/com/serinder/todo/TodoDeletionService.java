package com.serinder.todo;

import com.serinder.calendar.CalendarItemOrderOverride;
import com.serinder.calendar.CalendarItemPlacementRepository;
import com.serinder.recurrence.RecurringScheduleService;
import java.util.UUID;
import org.springframework.stereotype.Service;

@Service
class TodoDeletionService {
    private final TodoRepository todos;
    private final RecurringScheduleService recurringSchedules;
    private final CalendarItemPlacementRepository placements;

    TodoDeletionService(
            TodoRepository todos,
            RecurringScheduleService recurringSchedules,
            CalendarItemPlacementRepository placements) {
        this.todos = todos;
        this.recurringSchedules = recurringSchedules;
        this.placements = placements;
    }

    void delete(UUID userId, PersonalTodo todo) {
        if (todo.getRecurringScheduleId() != null && todo.getOccurrenceNumber() != null) {
            recurringSchedules.excludeOccurrence(
                    userId, todo.getRecurringScheduleId(), todo.getOccurrenceNumber());
        }
        placements.deleteByUserIdAndItemTypeAndItemId(
                userId, CalendarItemOrderOverride.ItemType.PERSONAL_TODO, todo.getId());
        todos.deleteByIdAndUserId(todo.getId(), userId);
    }
}
