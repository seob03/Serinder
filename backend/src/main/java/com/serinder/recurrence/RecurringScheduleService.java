package com.serinder.recurrence;

import com.serinder.calendar.CalendarItemOrderOverride;
import com.serinder.calendar.CalendarItemPlacement;
import com.serinder.calendar.CalendarItemPlacementRepository;
import com.serinder.calendar.CalendarItemResponse;
import com.serinder.calendar.CalendarItemService;
import com.serinder.common.RequestValidationException;
import com.serinder.common.ResourceNotFoundException;
import com.serinder.todo.PersonalTodo;
import com.serinder.todo.TodoColorPalette;
import com.serinder.todo.TodoRepository;
import java.time.DayOfWeek;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class RecurringScheduleService {
    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private static final CalendarItemOrderOverride.ItemType TODO =
            CalendarItemOrderOverride.ItemType.PERSONAL_TODO;

    private final RecurringScheduleRepository schedules;
    private final RecurringScheduleExclusionRepository exclusions;
    private final TodoRepository todos;
    private final CalendarItemPlacementRepository placements;
    private final CalendarItemService calendarItems;

    RecurringScheduleService(
            RecurringScheduleRepository schedules,
            RecurringScheduleExclusionRepository exclusions,
            TodoRepository todos,
            CalendarItemPlacementRepository placements,
            CalendarItemService calendarItems) {
        this.schedules = schedules;
        this.exclusions = exclusions;
        this.todos = todos;
        this.placements = placements;
        this.calendarItems = calendarItems;
    }

    @Transactional
    public Response create(UUID userId, Command command) {
        validate(command);
        Instant now = Instant.now();
        RecurringSchedule schedule = schedules.saveAndFlush(new RecurringSchedule(
                UUID.randomUUID(), userId, command.baseTitle(), command.registrationStartDate(),
                command.registrationEndDate(), command.weekday(), command.deadlineMode(),
                command.fixedDeadline(), command.relativeAmount(), TodoColorPalette.require(command.color()),
                command.important(), command.note(), now));
        generateMissing(schedule, Set.of(), now);
        return response(schedule);
    }

    @Transactional
    public Response update(UUID userId, UUID scheduleId, Command command) {
        validate(command);
        RecurringSchedule schedule = require(userId, scheduleId);
        Instant now = Instant.now();
        LocalDate today = LocalDate.now(SEOUL);
        Set<Integer> protectedNumbers = new HashSet<>();
        for (PersonalTodo todo : todos.findByRecurringScheduleIdOrderByOccurrenceNumberAsc(scheduleId)) {
            if (isProtected(userId, todo) || todo.getDueAt().atZone(SEOUL).toLocalDate().isBefore(today)) {
                protectedNumbers.add(todo.getOccurrenceNumber());
            } else {
                deleteOccurrence(userId, todo);
            }
        }
        schedule.update(command.baseTitle(), command.registrationStartDate(), command.registrationEndDate(),
                command.weekday(), command.deadlineMode(), command.fixedDeadline(), command.relativeAmount(),
                TodoColorPalette.require(command.color()), command.important(), command.note(), now);
        schedules.saveAndFlush(schedule);
        generateMissing(schedule, protectedNumbers, now);
        return response(schedule);
    }

    @Transactional(readOnly = true)
    public List<Response> list(UUID userId) {
        return schedules.findByUserIdOrderByFirstDateAsc(userId).stream().map(this::response).toList();
    }

    @Transactional
    public void delete(UUID userId, UUID scheduleId) {
        RecurringSchedule schedule = require(userId, scheduleId);
        for (PersonalTodo todo : todos.findByRecurringScheduleIdOrderByOccurrenceNumberAsc(scheduleId)) {
            deleteOccurrence(userId, todo);
        }
        schedules.deleteByIdAndUserId(schedule.getId(), userId);
    }

    @Transactional
    public void excludeOccurrence(UUID userId, UUID scheduleId, int occurrenceNumber) {
        require(userId, scheduleId);
        exclusions.save(new RecurringScheduleExclusion(
                scheduleId, userId, occurrenceNumber, Instant.now()));
    }

    private void generateMissing(RecurringSchedule schedule, Set<Integer> protectedNumbers, Instant now) {
        Set<Integer> unavailableNumbers = new HashSet<>(protectedNumbers);
        todos.findByRecurringScheduleIdOrderByOccurrenceNumberAsc(schedule.getId()).stream()
                .map(PersonalTodo::getOccurrenceNumber).forEach(unavailableNumbers::add);
        exclusions.findByScheduleIdAndUserId(schedule.getId(), schedule.getUserId()).stream()
                .map(RecurringScheduleExclusion::getOccurrenceNumber).forEach(unavailableNumbers::add);
        int number = 1;
        for (LocalDate date = schedule.getFirstDate();
                !date.isAfter(schedule.getRepeatUntil());
                date = date.plusWeeks(1), number++) {
            if (unavailableNumbers.contains(number)) continue;
            LocalDate deadline = schedule.deadlineFor(date);
            PersonalTodo todo = new PersonalTodo(
                    UUID.randomUUID(), schedule.getUserId(), schedule.getBaseTitle() + " " + number + "회차",
                    schedule.getNote(), atStart(date), atStart(deadline.plusDays(1)), true,
                    false, null, schedule.getColor(), schedule.isImportant(), null, 0, now);
            todo.attachToRecurring(schedule.getId(), number, now);
            todos.saveAndFlush(todo);
        }
    }

    private boolean isProtected(UUID userId, PersonalTodo todo) {
        if (todo.isCompleted() || todo.isDetached()) return true;
        CalendarItemPlacement placement = placements
                .findByUserIdAndItemTypeAndItemId(userId, TODO, todo.getId()).orElse(null);
        return placement != null && placement.isUserModified();
    }

    private void deleteOccurrence(UUID userId, PersonalTodo todo) {
        placements.deleteByUserIdAndItemTypeAndItemId(userId, TODO, todo.getId());
        todos.deleteById(todo.getId());
    }

    private Response response(RecurringSchedule schedule) {
        List<CalendarItemResponse> occurrences = new ArrayList<>();
        for (PersonalTodo todo : todos.findByRecurringScheduleIdOrderByOccurrenceNumberAsc(schedule.getId())) {
            occurrences.add(calendarItems.item(schedule.getUserId(), TODO, todo.getId()));
        }
        occurrences.sort(Comparator.comparing(CalendarItemResponse::startsAt)
                .thenComparing(CalendarItemResponse::id));
        return new Response(
                schedule.getId(), schedule.getBaseTitle(), schedule.getRegistrationStartDate(),
                schedule.getRepeatUntil(), schedule.getWeekday(), schedule.getDeadlineMode(),
                schedule.getFixedDeadline(), schedule.getRelativeAmount(), schedule.getColor(),
                schedule.isImportant(), schedule.getNote(), occurrences);
    }

    private RecurringSchedule require(UUID userId, UUID id) {
        return schedules.findByIdAndUserId(id, userId).orElseThrow(ResourceNotFoundException::new);
    }

    private void validate(Command command) {
        if (command.baseTitle() == null || command.baseTitle().isBlank()
                || command.baseTitle().length() > 200
                || command.registrationStartDate() == null || command.registrationEndDate() == null
                || command.weekday() == null
                || command.registrationEndDate().isBefore(command.registrationStartDate())
                || command.deadlineMode() == null) {
            invalid();
        }
        if (command.deadlineMode() == RecurringSchedule.DeadlineMode.FIXED_DATE) {
            if (command.fixedDeadline() == null || command.relativeAmount() != null) invalid();
            if (command.fixedDeadline().isBefore(lastOccurrence(command))) invalid();
        } else if (command.deadlineMode() == RecurringSchedule.DeadlineMode.RELATIVE) {
            if (command.fixedDeadline() != null || command.relativeAmount() == null
                    || command.relativeAmount() < 1 || command.relativeAmount() > 30) invalid();
        } else if (command.fixedDeadline() != null || command.relativeAmount() != null) {
            invalid();
        }
        if (command.note() != null && command.note().length() > 2000) invalid();
    }

    private LocalDate lastOccurrence(Command command) {
        LocalDate last = firstOnOrAfter(command.registrationStartDate(), command.weekday());
        if (last.isAfter(command.registrationEndDate())) invalid();
        while (!last.plusWeeks(1).isAfter(command.registrationEndDate())) {
            last = last.plusWeeks(1);
        }
        return last;
    }

    private LocalDate firstOnOrAfter(LocalDate start, DayOfWeek weekday) {
        int days = Math.floorMod(weekday.getValue() - start.getDayOfWeek().getValue(), 7);
        return start.plusDays(days);
    }

    private void invalid() {
        throw new RequestValidationException(
                "INVALID_RECURRING_SCHEDULE", "반복 일정 설정을 다시 확인해 주세요.");
    }

    private Instant atStart(LocalDate date) {
        return date.atStartOfDay(SEOUL).toInstant();
    }

    public record Command(
            String baseTitle,
            LocalDate registrationStartDate,
            LocalDate registrationEndDate,
            DayOfWeek weekday,
            RecurringSchedule.DeadlineMode deadlineMode,
            LocalDate fixedDeadline,
            Integer relativeAmount,
            String color,
            boolean important,
            String note) {}

    public record Response(
            UUID id,
            String baseTitle,
            LocalDate registrationStartDate,
            LocalDate registrationEndDate,
            DayOfWeek weekday,
            RecurringSchedule.DeadlineMode deadlineMode,
            LocalDate fixedDeadline,
            Integer relativeAmount,
            String color,
            boolean important,
            String note,
            List<CalendarItemResponse> occurrences) {}
}
