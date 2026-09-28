package com.serinder.event;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.repository.Repository;

public interface EventStateRepository extends Repository<EventState, UUID> {
    <S extends EventState> S save(S state);
    <S extends EventState> S saveAndFlush(S state);
    Optional<EventState> findByIdAndUserId(UUID id, UUID userId);
    Optional<EventState> findByUserIdAndEventId(UUID userId, UUID eventId);
    List<EventState> findByUserIdAndEventIdIn(UUID userId, Collection<UUID> eventIds);
}
