package com.serinder.event;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface EventRepository extends Repository<ImportedEvent, UUID> {
    <S extends ImportedEvent> S save(S event);
    <S extends ImportedEvent> S saveAndFlush(S event);
    Optional<ImportedEvent> findByIdAndUserId(UUID id, UUID userId);
    Optional<ImportedEvent> findByUserIdAndSourceUid(UUID userId, String sourceUid);
    List<ImportedEvent> findByUserIdAndSourceStatus(UUID userId, ImportedEvent.SourceStatus sourceStatus);
    List<ImportedEvent> findByUserIdAndStartsAtGreaterThanEqualAndStartsAtLessThan(
            UUID userId, Instant from, Instant to);

    @Query("""
            select event from ImportedEvent event
            where event.userId = :userId
              and event.sourceStatus = com.serinder.event.ImportedEvent.SourceStatus.ACTIVE
              and event.startsAt < :to
              and ((event.endsAt is null and event.startsAt >= :from) or event.endsAt > :from)
            """)
    List<ImportedEvent> findCalendarRangeByUserId(
            @Param("userId") UUID userId, @Param("from") Instant from, @Param("to") Instant to);
}
