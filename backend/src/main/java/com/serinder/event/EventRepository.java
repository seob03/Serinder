package com.serinder.event;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

public interface EventRepository extends Repository<ImportedEvent, UUID> {
    <S extends ImportedEvent> S save(S event);
    <S extends ImportedEvent> S saveAndFlush(S event);
    Optional<ImportedEvent> findByIdAndUserId(UUID id, UUID userId);
    Optional<ImportedEvent> findByUserIdAndSourceUid(UUID userId, String sourceUid);
    List<ImportedEvent> findByUserIdAndSourceStatus(UUID userId, ImportedEvent.SourceStatus sourceStatus);
    List<ImportedEvent> findByUserIdAndStartsAtGreaterThanEqualAndStartsAtLessThan(
            UUID userId, Instant from, Instant to);
}
