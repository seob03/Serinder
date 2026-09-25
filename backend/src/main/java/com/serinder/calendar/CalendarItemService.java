package com.serinder.calendar;

import com.serinder.common.RequestValidationException;
import com.serinder.common.ResourceNotFoundException;
import com.serinder.course.Course;
import com.serinder.course.CourseRepository;
import com.serinder.event.EventRepository;
import com.serinder.event.EventState;
import com.serinder.event.EventStateRepository;
import com.serinder.event.ImportedEvent;
import com.serinder.todo.PersonalTodo;
import com.serinder.todo.TodoFolder;
import com.serinder.todo.TodoFolderRepository;
import com.serinder.todo.TodoRepository;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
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
    private final CalendarItemPlacementRepository placements;

    CalendarItemService(
            EventRepository events,
            EventStateRepository states,
            TodoRepository todos,
            TodoFolderRepository folders,
            CourseRepository courses,
            CalendarItemOrderOverrideRepository orderOverrides,
            CalendarItemPlacementRepository placements) {
        this.events = events;
        this.states = states;
        this.todos = todos;
        this.folders = folders;
        this.courses = courses;
        this.orderOverrides = orderOverrides;
        this.placements = placements;
    }

    @Transactional(readOnly = true)
    public List<CalendarItemResponse> items(
            UUID userId, Instant from, Instant to, Set<UUID> courseIds, boolean includeCompleted) {
        if (from == null || to == null || !from.isBefore(to)) {
            throw new RequestValidationException("INVALID_RANGE", "from must be before to");
        }
        LocalDate fromDate = seoulDate(from);
        LocalDate toDate = seoulDate(to.minusNanos(1));
        Map<OrderKey, Integer> overrides = loadOrderOverrides(userId, fromDate, toDate);
        Map<PlacementKey, CalendarItemPlacement> placementByItem = placementMap(userId);
        Set<PlacementKey> rendered = new HashSet<>();
        List<CalendarItemResponse> result = new ArrayList<>();

        for (ImportedEvent event : events.findByUserIdAndStartsAtGreaterThanEqualAndStartsAtLessThan(
                userId, from, to)) {
            if (event.getSourceStatus() != ImportedEvent.SourceStatus.ACTIVE) continue;
            CalendarItemPlacement placement = placementByItem.get(
                    new PlacementKey(CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, event.getId()));
            if (!visibleInRange(placement, fromDate, toDate)) continue;
            if (!courseIds.isEmpty() && !courseIds.contains(event.getCourseId())) continue;
            CalendarItemResponse response = eventResponse(userId, event, placement, fromDate, toDate, overrides);
            if (includeCompleted || !response.completed()) result.add(response);
            rendered.add(new PlacementKey(CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, event.getId()));
        }
        for (PersonalTodo todo : todos.findByUserIdAndDueAtGreaterThanEqualAndDueAtLessThan(
                userId, from, to)) {
            CalendarItemPlacement placement = placementByItem.get(
                    new PlacementKey(CalendarItemOrderOverride.ItemType.PERSONAL_TODO, todo.getId()));
            if (!visibleInRange(placement, fromDate, toDate)) continue;
            CalendarItemResponse response = todoResponse(userId, todo, placement, fromDate, toDate, overrides);
            if (includeCompleted || !response.completed()) result.add(response);
            rendered.add(new PlacementKey(CalendarItemOrderOverride.ItemType.PERSONAL_TODO, todo.getId()));
        }

        for (CalendarItemPlacement placement : placements
                .findByUserIdAndScheduledDateGreaterThanEqualAndScheduledDateLessThanEqual(
                        userId, fromDate, toDate)) {
            PlacementKey key = new PlacementKey(placement.getItemType(), placement.getItemId());
            if (!rendered.add(key)) continue;
            CalendarItemResponse response = switch (placement.getItemType()) {
                case IMPORTED_EVENT -> {
                    ImportedEvent event = events.findByIdAndUserId(placement.getItemId(), userId)
                            .orElseThrow(ResourceNotFoundException::new);
                    if (event.getSourceStatus() != ImportedEvent.SourceStatus.ACTIVE) yield null;
                    if (!courseIds.isEmpty() && !courseIds.contains(event.getCourseId())) yield null;
                    yield eventResponse(userId, event, placement, fromDate, toDate, overrides);
                }
                case PERSONAL_TODO -> todos.findByIdAndUserId(placement.getItemId(), userId)
                        .map(todo -> todoResponse(userId, todo, placement, fromDate, toDate, overrides))
                        .orElseThrow(ResourceNotFoundException::new);
            };
            if (response != null && (includeCompleted || !response.completed())) result.add(response);
        }

        result.sort(Comparator.comparing((CalendarItemResponse item) -> seoulDate(item.startsAt()))
                .thenComparingInt(CalendarItemResponse::displayOrder)
                .thenComparing((CalendarItemResponse item) -> !item.allDay())
                .thenComparing(CalendarItemResponse::startsAt)
                .thenComparing(CalendarItemResponse::type)
                .thenComparing(CalendarItemResponse::id));
        return result;
    }

    @Transactional(readOnly = true)
    public List<CalendarItemResponse> library(UUID userId) {
        return placements.findByUserIdAndScheduledDateIsNull(userId).stream()
                .sorted(Comparator.comparing(CalendarItemPlacement::getFolderId,
                                Comparator.nullsFirst(Comparator.naturalOrder()))
                        .thenComparingInt(CalendarItemPlacement::getDisplayOrder)
                        .thenComparing(CalendarItemPlacement::getItemId))
                .filter(placement -> placementReferencesVisibleItem(userId, placement))
                .map(placement -> item(userId, placement.getItemType(), placement.getItemId()))
                .toList();
    }

    @Transactional(readOnly = true)
    public List<CalendarItemResponse> allTodos(UUID userId) {
        Map<PlacementKey, CalendarItemPlacement> placementByItem = placementMap(userId);
        return todos.findByUserId(userId).stream()
                .sorted(Comparator.comparing(PersonalTodo::getFolderId,
                                Comparator.nullsFirst(Comparator.naturalOrder()))
                        .thenComparingInt(PersonalTodo::getDisplayOrder)
                        .thenComparing(PersonalTodo::getTitle)
                        .thenComparing(PersonalTodo::getId))
                .map(todo -> todoResponse(
                        userId,
                        todo,
                        placementByItem.get(new PlacementKey(
                                CalendarItemOrderOverride.ItemType.PERSONAL_TODO, todo.getId())),
                        null,
                        null,
                        Map.of()))
                .toList();
    }

    private boolean placementReferencesVisibleItem(UUID userId, CalendarItemPlacement placement) {
        return switch (placement.getItemType()) {
            case IMPORTED_EVENT -> events.findByIdAndUserId(placement.getItemId(), userId)
                    .filter(event -> event.getSourceStatus() == ImportedEvent.SourceStatus.ACTIVE)
                    .isPresent();
            case PERSONAL_TODO -> todos.findByIdAndUserId(placement.getItemId(), userId).isPresent();
        };
    }

    @Transactional(readOnly = true)
    public CalendarItemResponse item(
            UUID userId, CalendarItemOrderOverride.ItemType type, UUID itemId) {
        CalendarItemPlacement placement = placements
                .findByUserIdAndItemTypeAndItemId(userId, type, itemId).orElse(null);
        return switch (type) {
            case IMPORTED_EVENT -> eventResponse(
                    userId,
                    events.findByIdAndUserId(itemId, userId)
                            .filter(event -> event.getSourceStatus() == ImportedEvent.SourceStatus.ACTIVE)
                            .orElseThrow(ResourceNotFoundException::new),
                    placement, null, null, Map.of());
            case PERSONAL_TODO -> todoResponse(
                    userId,
                    todos.findByIdAndUserId(itemId, userId).orElseThrow(ResourceNotFoundException::new),
                    placement, null, null, Map.of());
        };
    }

    public static CalendarItemResponse event(ImportedEvent event, Course course, EventState state) {
        int baselineOrder = state == null ? 0 : state.getDisplayOrder();
        return new CalendarItemResponse(
                "IMPORTED_EVENT", event.getId(), event.getEffectiveTitle(), event.getStartsAt(), event.getStartsAt(),
                event.getEndsAt(),
                event.isAllDay(), state != null && state.isCompleted(), state == null ? null : state.getCompletedAt(),
                course.getColor(), course.getId(), course.getName(),
                state != null && state.isImportant(), null, null, baselineOrder,
                baselineOrderForStart(event.getStartsAt(), baselineOrder), seoulDate(event.getStartsAt()), false, false,
                null, null);
    }

    public static CalendarItemResponse todo(PersonalTodo todo, TodoFolder folder) {
        return new CalendarItemResponse(
                "PERSONAL_TODO", todo.getId(), todo.getTitle(), todo.getDueAt(), todo.getDueAt(),
                todo.getEndsAt(), todo.isAllDay(),
                todo.isCompleted(), todo.getCompletedAt(), todo.getColor(), null, todoSubject(todo),
                todo.isImportant(), todo.getFolderId(), folder == null ? null : folder.getName(),
                todo.getDisplayOrder(), baselineOrderForStart(todo.getDueAt(), todo.getDisplayOrder()),
                seoulDate(todo.getDueAt()), false, false, null, null);
    }

    private CalendarItemResponse eventResponse(
            UUID userId,
            ImportedEvent event,
            CalendarItemPlacement placement,
            LocalDate fromDate,
            LocalDate toDate,
            Map<OrderKey, Integer> overrides) {
        Course course = courses.findByIdAndUserId(event.getCourseId(), userId).orElseThrow();
        EventState state = states.findByUserIdAndEventId(userId, event.getId()).orElse(null);
        int baselineOrder = placement == null
                ? state == null ? 0 : state.getDisplayOrder()
                : placement.getDisplayOrder();
        Instant effectiveStart = effectiveStart(event.getStartsAt(), event.isAllDay(), placement);
        Map<String, Integer> orders = responseOrders(
                effectiveStart, event.getEndsAt(), event.isAllDay(), fromDate, toDate,
                CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, event.getId(), baselineOrder, overrides, placement);
        int effectiveOrder = orders.getOrDefault(seoulDate(effectiveStart).toString(), baselineOrder);
        TodoFolder folder = placement == null || placement.getFolderId() == null
                ? null : folders.findByIdAndUserId(placement.getFolderId(), userId).orElse(null);
        return new CalendarItemResponse(
                "IMPORTED_EVENT", event.getId(), event.getEffectiveTitle(), effectiveStart, event.getStartsAt(),
                event.getEndsAt(),
                event.isAllDay(), state != null && state.isCompleted(), state == null ? null : state.getCompletedAt(),
                course.getColor(), course.getId(), course.getName(),
                state != null && state.isImportant(), placement == null ? null : placement.getFolderId(),
                folder == null ? null : folder.getName(), effectiveOrder, orders,
                placement == null ? seoulDate(event.getStartsAt()) : placement.getScheduledDate(),
                placement != null && placement.getScheduledDate() == null,
                placement != null && placement.isUserModified(),
                placement == null ? null : placement.getPlannedStartAt(),
                placement == null ? null : placement.getPlannedEndAt());
    }

    private CalendarItemResponse todoResponse(
            UUID userId,
            PersonalTodo todo,
            CalendarItemPlacement placement,
            LocalDate fromDate,
            LocalDate toDate,
            Map<OrderKey, Integer> overrides) {
        int baselineOrder = placement == null ? todo.getDisplayOrder() : placement.getDisplayOrder();
        Instant effectiveStart = effectiveStart(todo.getDueAt(), todo.isAllDay(), placement);
        Map<String, Integer> orders = responseOrders(
                effectiveStart, todo.getEndsAt(), todo.isAllDay(), fromDate, toDate,
                CalendarItemOrderOverride.ItemType.PERSONAL_TODO, todo.getId(), baselineOrder, overrides, placement);
        int effectiveOrder = orders.getOrDefault(seoulDate(effectiveStart).toString(), baselineOrder);
        UUID folderId = placement == null ? todo.getFolderId() : placement.getFolderId();
        TodoFolder folder = folderId == null ? null : folders.findByIdAndUserId(folderId, userId).orElse(null);
        return new CalendarItemResponse(
                "PERSONAL_TODO", todo.getId(), todo.getTitle(), effectiveStart, todo.getDueAt(),
                todo.getEndsAt(), todo.isAllDay(),
                todo.isCompleted(), todo.getCompletedAt(), todo.getColor(), null, todoSubject(todo),
                todo.isImportant(), folderId, folder == null ? null : folder.getName(), effectiveOrder, orders,
                placement == null ? seoulDate(todo.getDueAt()) : placement.getScheduledDate(),
                placement != null && placement.getScheduledDate() == null,
                placement != null && placement.isUserModified(),
                placement == null ? null : placement.getPlannedStartAt(),
                placement == null ? null : placement.getPlannedEndAt());
    }

    private static String todoSubject(PersonalTodo todo) {
        return todo.getSubject() == null || todo.getSubject().isBlank()
                ? "미분류•기타"
                : todo.getSubject();
    }

    private Map<OrderKey, Integer> loadOrderOverrides(UUID userId, LocalDate fromDate, LocalDate toDate) {
        Map<OrderKey, Integer> overrides = new HashMap<>();
        for (CalendarItemOrderOverride override : orderOverrides
                .findByUserIdAndCalendarDateGreaterThanEqualAndCalendarDateLessThanEqual(userId, fromDate, toDate)) {
            overrides.put(new OrderKey(override.getCalendarDate(), override.getItemType(), override.getItemId()),
                    override.getDisplayOrder());
        }
        return overrides;
    }

    private Map<PlacementKey, CalendarItemPlacement> placementMap(UUID userId) {
        Map<PlacementKey, CalendarItemPlacement> result = new HashMap<>();
        for (CalendarItemPlacement placement : placements.findByUserId(userId)) {
            result.put(new PlacementKey(placement.getItemType(), placement.getItemId()), placement);
        }
        return result;
    }

    private static boolean visibleInRange(
            CalendarItemPlacement placement, LocalDate fromDate, LocalDate toDate) {
        if (placement == null) return true;
        LocalDate date = placement.getScheduledDate();
        return date != null && !date.isBefore(fromDate) && !date.isAfter(toDate);
    }

    private static Instant effectiveStart(
            Instant original, boolean allDay, CalendarItemPlacement placement) {
        if (placement == null || placement.getScheduledDate() == null) return original;
        LocalTime time = allDay ? LocalTime.MIDNIGHT : original.atZone(SEOUL).toLocalTime();
        return placement.getScheduledDate().atTime(time).atZone(SEOUL).toInstant();
    }

    private static Map<String, Integer> responseOrders(
            Instant startsAt,
            Instant endsAt,
            boolean allDay,
            LocalDate fromDate,
            LocalDate toDate,
            CalendarItemOrderOverride.ItemType type,
            UUID itemId,
            int baselineOrder,
            Map<OrderKey, Integer> overrides,
            CalendarItemPlacement placement) {
        if (placement != null && placement.getScheduledDate() == null) return Map.of();
        LocalDate date = seoulDate(startsAt);
        int order = placement == null
                ? overrides.getOrDefault(new OrderKey(date, type, itemId), baselineOrder)
                : baselineOrder;
        return Map.of(date.toString(), order);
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

    private static LocalDate seoulDate(Instant instant) {
        return instant.atZone(SEOUL).toLocalDate();
    }

    private record OrderKey(
            LocalDate date, CalendarItemOrderOverride.ItemType itemType, UUID itemId) {}
    private record PlacementKey(CalendarItemOrderOverride.ItemType itemType, UUID itemId) {}
}
