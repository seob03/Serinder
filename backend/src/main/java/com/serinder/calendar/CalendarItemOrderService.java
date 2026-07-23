package com.serinder.calendar;

import com.serinder.calendar.CalendarItemOrderOverride.ItemType;
import com.serinder.common.RequestValidationException;
import com.serinder.common.ResourceNotFoundException;
import com.serinder.event.EventRepository;
import com.serinder.event.ImportedEvent;
import com.serinder.todo.PersonalTodo;
import com.serinder.todo.TodoRepository;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
class CalendarItemOrderService {
    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");

    private final CalendarItemOrderOverrideRepository overrides;
    private final CalendarItemPlacementRepository placements;
    private final EventRepository events;
    private final TodoRepository todos;

    CalendarItemOrderService(
            CalendarItemOrderOverrideRepository overrides,
            CalendarItemPlacementRepository placements,
            EventRepository events,
            TodoRepository todos) {
        this.overrides = overrides;
        this.placements = placements;
        this.events = events;
        this.todos = todos;
    }

    @Transactional
    void reorder(UUID userId, LocalDate date, List<ReorderItem> items) {
        validateUniqueItemsAndOrders(items);
        for (ReorderItem item : items) requireOwnedItemOnDate(userId, date, item);

        Instant now = Instant.now();
        List<CalendarItemOrderOverride> changed = new ArrayList<>();
        for (ReorderItem item : items) {
            CalendarItemOrderOverride override = overrides
                    .findByUserIdAndCalendarDateAndItemTypeAndItemId(userId, date, item.type(), item.id())
                    .orElseGet(() -> new CalendarItemOrderOverride(
                            UUID.randomUUID(), userId, date, item.type(), item.id(), item.displayOrder(), now));
            override.updateDisplayOrder(item.displayOrder(), now);
            changed.add(override);
        }
        overrides.saveAllAndFlush(changed);
    }

    private void validateUniqueItemsAndOrders(List<ReorderItem> items) {
        Set<ItemKey> itemKeys = new HashSet<>();
        Set<Integer> displayOrders = new HashSet<>();
        for (ReorderItem item : items) {
            if (!itemKeys.add(new ItemKey(item.type(), item.id())) || !displayOrders.add(item.displayOrder())) {
                throw new RequestValidationException(
                        "INVALID_REORDER_ITEMS", "items and displayOrder values must be unique");
            }
        }
    }

    private void requireOwnedItemOnDate(UUID userId, LocalDate date, ReorderItem item) {
        CalendarItemPlacement placement = placements
                .findByUserIdAndItemTypeAndItemId(userId, item.type(), item.id())
                .orElse(null);
        if (placement != null) {
            if (!date.equals(placement.getScheduledDate())) {
                throw new RequestValidationException(
                        "ITEM_NOT_ON_DATE", "Calendar item does not occur on date");
            }
            return;
        }
        boolean occursOnDate;
        if (item.type() == ItemType.IMPORTED_EVENT) {
            ImportedEvent event = events.findByIdAndUserId(item.id(), userId)
                    .orElseThrow(ResourceNotFoundException::new);
            occursOnDate = occursOnDate(event.getStartsAt(), event.getEndsAt(), event.isAllDay(), date);
        } else {
            PersonalTodo todo = todos.findByIdAndUserId(item.id(), userId)
                    .orElseThrow(ResourceNotFoundException::new);
            occursOnDate = occursOnDate(todo.getDueAt(), todo.getEndsAt(), todo.isAllDay(), date);
        }
        if (!occursOnDate) {
            throw new RequestValidationException("ITEM_NOT_ON_DATE", "Calendar item does not occur on date");
        }
    }

    static boolean occursOnDate(Instant startsAt, Instant endsAt, boolean allDay, LocalDate date) {
        LocalDate startsOn = startsAt.atZone(SEOUL).toLocalDate();
        if (endsAt == null) return startsOn.equals(date);
        LocalDate endsOn = endsAt.atZone(SEOUL).toLocalDate();
        LocalDate inclusiveEnd = allDay ? endsOn.minusDays(1) : endsOn;
        return !date.isBefore(startsOn) && !date.isAfter(inclusiveEnd);
    }

    record ReorderItem(ItemType type, UUID id, int displayOrder) {}

    private record ItemKey(ItemType type, UUID id) {}
}
