package com.serinder.calendar;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.Repository;
import org.springframework.data.repository.query.Param;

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

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("""
            update CalendarItemPlacement placement set placement.folderId = null
            where placement.userId = :userId and placement.folderId = :folderId
            """)
    int clearFolder(@Param("userId") UUID userId, @Param("folderId") UUID folderId);
}
