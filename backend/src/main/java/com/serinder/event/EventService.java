package com.serinder.event;

import com.serinder.calendar.CalendarItemOrderOverride;
import com.serinder.calendar.CalendarItemPlacementRepository;
import com.serinder.common.ResourceNotFoundException;
import java.time.Instant;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
class EventService {
    private final EventRepository events;
    private final CalendarItemPlacementRepository placements;

    EventService(EventRepository events, CalendarItemPlacementRepository placements) {
        this.events = events;
        this.placements = placements;
    }

    @Transactional
    void delete(UUID userId, UUID eventId) {
        ImportedEvent event = events.findByIdAndUserId(eventId, userId)
                .filter(candidate -> candidate.getSourceStatus() != ImportedEvent.SourceStatus.DELETED)
                .orElseThrow(ResourceNotFoundException::new);
        event.delete(Instant.now());
        events.saveAndFlush(event);
        placements.deleteByUserIdAndItemTypeAndItemId(
                userId, CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, eventId);
    }
}
