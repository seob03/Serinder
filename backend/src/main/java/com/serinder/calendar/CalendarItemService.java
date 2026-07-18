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
import com.serinder.todo.TodoFolder;
import com.serinder.todo.TodoFolderRepository;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class CalendarItemService {
    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private final EventRepository events;
    private final EventStateRepository states;
    private final TodoRepository todos;
    private final TodoFolderRepository folders;
    private final CourseRepository courses;
    private final CalendarItemOrderOverrideRepository orderOverrides;

    CalendarItemService(
            EventRepository events,
            EventStateRepository states,
            TodoRepository todos,
            TodoFolderRepository folders,
            CourseRepository courses,
            CalendarItemOrderOverrideRepository orderOverrides) {
        this.events = events;
        this.states = states;
        this.todos = todos;
        this.folders = folders;
        this.courses = courses;
        this.orderOverrides = orderOverrides;
    }

    @Transactional(readOnly = true)
    public List<CalendarItemResponse> items(
            UUID userId, Instant from, Instant to, Set<UUID> courseIds, boolean includeCompleted) {
        if (from == null || to == null || !from.isBefore(to)) {
            throw new RequestValidationException("INVALID_RANGE", "from must be before to");
        }
        LocalDate fromDate = seoulDate(from);
        LocalDate toDate = seoulDate(to.minusNanos(1));
        Map<OrderKey, Integer> overrides = new HashMap<>();
        for (CalendarItemOrderOverride override : orderOverrides
                .findByUserIdAndCalendarDateGreaterThanEqualAndCalendarDateLessThanEqual(userId, fromDate, toDate)) {
            overrides.put(new OrderKey(override.getCalendarDate(), override.getItemType(), override.getItemId()),
                    override.getDisplayOrder());
        }
        List<CalendarItemResponse> result = new ArrayList<>();
        for (ImportedEvent event : events.findOverlappingCalendarRangeByUserId(userId, from, to)) {
            if (!courseIds.isEmpty() && !courseIds.contains(event.getCourseId())) continue;
            Course course = courses.findByIdAndUserId(event.getCourseId(), userId).orElseThrow();
            EventState state = states.findByUserIdAndEventId(userId, event.getId()).orElse(null);
            int baselineOrder = state == null ? 0 : state.getDisplayOrder();
            Map<String, Integer> orders = ordersByDate(
                    event.getStartsAt(), event.getEndsAt(), event.isAllDay(), fromDate, toDate,
                    CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, event.getId(), baselineOrder, overrides);
            CalendarItemResponse response = event(event, course, state, orders);
            if (includeCompleted || !response.completed()) result.add(response);
        }
        for (PersonalTodo todo : todos.findOverlappingCalendarRangeByUserId(userId, from, to)) {
            TodoFolder folder = todo.getFolderId() == null ? null
                    : folders.findByIdAndUserId(todo.getFolderId(), userId).orElse(null);
            Map<String, Integer> orders = ordersByDate(
                    todo.getDueAt(), todo.getEndsAt(), todo.isAllDay(), fromDate, toDate,
                    CalendarItemOrderOverride.ItemType.PERSONAL_TODO, todo.getId(), todo.getDisplayOrder(), overrides);
            CalendarItemResponse response = todo(todo, folder, orders);
            if (includeCompleted || !response.completed()) result.add(response);
        }
        result.sort(Comparator.comparing((CalendarItemResponse item) -> seoulDate(item.startsAt()))
                .thenComparingInt(CalendarItemResponse::displayOrder)
                .thenComparing((CalendarItemResponse item) -> !item.allDay())
                .thenComparing(CalendarItemResponse::startsAt)
                .thenComparing(CalendarItemResponse::type)
                .thenComparing(CalendarItemResponse::id));
        return result;
    }

    private static LocalDate seoulDate(Instant instant) {
        return instant.atZone(SEOUL).toLocalDate();
    }

    public static CalendarItemResponse event(ImportedEvent event, Course course, EventState state) {
        int baselineOrder = state == null ? 0 : state.getDisplayOrder();
        return event(event, course, state, baselineOrderForStart(event.getStartsAt(), baselineOrder));
    }

    private static CalendarItemResponse event(
            ImportedEvent event, Course course, EventState state, Map<String, Integer> displayOrderByDate) {
        int baselineOrder = state == null ? 0 : state.getDisplayOrder();
        return new CalendarItemResponse(
                "IMPORTED_EVENT", event.getId(), event.getSummary(), event.getStartsAt(), event.getEndsAt(),
                event.isAllDay(), state != null && state.isCompleted(), state == null ? null : state.getCompletedAt(),
                state == null ? null : state.getNote(), course.getColor(), course.getId(), course.getName(),
                state != null && state.isImportant(), null, null,
                startDateOrder(event.getStartsAt(), baselineOrder, displayOrderByDate), displayOrderByDate);
    }

    public static CalendarItemResponse todo(PersonalTodo todo, TodoFolder folder) {
        return todo(todo, folder, baselineOrderForStart(todo.getDueAt(), todo.getDisplayOrder()));
    }

    private static CalendarItemResponse todo(
            PersonalTodo todo, TodoFolder folder, Map<String, Integer> displayOrderByDate) {
        return new CalendarItemResponse(
                "PERSONAL_TODO", todo.getId(), todo.getTitle(), todo.getDueAt(), todo.getEndsAt(), todo.isAllDay(),
                todo.isCompleted(), todo.getCompletedAt(), todo.getNote(), todo.getColor(), null, null,
                todo.isImportant(), todo.getFolderId(), folder == null ? null : folder.getName(),
                startDateOrder(todo.getDueAt(), todo.getDisplayOrder(), displayOrderByDate), displayOrderByDate);
    }

    private static Map<String, Integer> ordersByDate(
            Instant startsAt,
            Instant endsAt,
            boolean allDay,
            LocalDate fromDate,
            LocalDate toDate,
            CalendarItemOrderOverride.ItemType type,
            UUID itemId,
            int baselineOrder,
            Map<OrderKey, Integer> overrides) {
        LocalDate first = seoulDate(startsAt);
        LocalDate last = occurrenceEndDate(startsAt, endsAt, allDay);
        if (first.isBefore(fromDate)) first = fromDate;
        if (last.isAfter(toDate)) last = toDate;

        Map<String, Integer> orders = new LinkedHashMap<>();
        for (LocalDate date = first; !date.isAfter(last); date = date.plusDays(1)) {
            orders.put(date.toString(), overrides.getOrDefault(new OrderKey(date, type, itemId), baselineOrder));
        }
        return Map.copyOf(orders);
    }

    private static LocalDate occurrenceEndDate(Instant startsAt, Instant endsAt, boolean allDay) {
        if (endsAt == null) return seoulDate(startsAt);
        LocalDate endDate = seoulDate(endsAt);
        return allDay ? endDate.minusDays(1) : endDate;
    }

    private static Map<String, Integer> baselineOrderForStart(Instant startsAt, int baselineOrder) {
        return Map.of(seoulDate(startsAt).toString(), baselineOrder);
    }

    private static int startDateOrder(
            Instant startsAt, int baselineOrder, Map<String, Integer> displayOrderByDate) {
        return displayOrderByDate.getOrDefault(seoulDate(startsAt).toString(), baselineOrder);
    }

    private record OrderKey(
            LocalDate date, CalendarItemOrderOverride.ItemType itemType, UUID itemId) {}
}
