package com.serinder.calendar;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

interface CalendarItemOrderOverrideRepository extends Repository<CalendarItemOrderOverride, UUID> {
    Optional<CalendarItemOrderOverride> findByUserIdAndCalendarDateAndItemTypeAndItemId(
            UUID userId,
            LocalDate calendarDate,
            CalendarItemOrderOverride.ItemType itemType,
            UUID itemId);

    List<CalendarItemOrderOverride> findByUserIdAndCalendarDateGreaterThanEqualAndCalendarDateLessThanEqual(
            UUID userId, LocalDate from, LocalDate to);

    <S extends CalendarItemOrderOverride> List<S> saveAllAndFlush(Iterable<S> overrides);
}
