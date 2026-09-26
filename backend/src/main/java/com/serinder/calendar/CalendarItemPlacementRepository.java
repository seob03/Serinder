package com.serinder.calendar;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

public interface CalendarItemPlacementRepository extends Repository<CalendarItemPlacement, UUID> {
    <S extends CalendarItemPlacement> S saveAndFlush(S placement);
    <S extends CalendarItemPlacement> List<S> saveAllAndFlush(Iterable<S> placements);
    Optional<CalendarItemPlacement> findByUserIdAndItemTypeAndItemId(
            UUID userId, CalendarItemOrderOverride.ItemType itemType, UUID itemId);
    List<CalendarItemPlacement> findByUserId(UUID userId);
    List<CalendarItemPlacement> findByUserIdAndScheduledDateIsNull(UUID userId);
    List<CalendarItemPlacement> findByUserIdAndScheduledDateGreaterThanEqualAndScheduledDateLessThanEqual(
            UUID userId, LocalDate from, LocalDate to);
    void deleteByUserIdAndItemTypeAndItemId(
            UUID userId, CalendarItemOrderOverride.ItemType itemType, UUID itemId);
}
