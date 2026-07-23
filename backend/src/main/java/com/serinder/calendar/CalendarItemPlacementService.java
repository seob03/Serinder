package com.serinder.calendar;

import com.serinder.common.RequestValidationException;
import com.serinder.common.ResourceNotFoundException;
import com.serinder.event.EventRepository;
import com.serinder.event.ImportedEvent;
import com.serinder.todo.TodoFolderRepository;
import com.serinder.todo.TodoRepository;
import java.time.Instant;
import java.time.LocalDate;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class CalendarItemPlacementService {
    private final CalendarItemPlacementRepository placements;
    private final EventRepository events;
    private final TodoRepository todos;
    private final TodoFolderRepository folders;

    CalendarItemPlacementService(
            CalendarItemPlacementRepository placements,
            EventRepository events,
            TodoRepository todos,
            TodoFolderRepository folders) {
        this.placements = placements;
        this.events = events;
        this.todos = todos;
        this.folders = folders;
    }

    @Transactional
    public CalendarItemPlacement move(
            UUID userId,
            CalendarItemOrderOverride.ItemType type,
            UUID itemId,
            LocalDate scheduledDate,
            UUID folderId,
            int displayOrder) {
        requireOwnedItem(userId, type, itemId);
        if (displayOrder < 0) {
            throw new RequestValidationException("INVALID_PLACEMENT", "displayOrder must not be negative");
        }
        if (scheduledDate != null && folderId != null) {
            throw new RequestValidationException(
                    "INVALID_PLACEMENT", "scheduled items cannot belong to a library folder");
        }
        if (folderId != null && folders.findByIdAndUserId(folderId, userId).isEmpty()) {
            throw new ResourceNotFoundException();
        }
        Instant now = Instant.now();
        CalendarItemPlacement placement = placements
                .findByUserIdAndItemTypeAndItemId(userId, type, itemId)
                .orElseGet(() -> new CalendarItemPlacement(UUID.randomUUID(), userId, type, itemId, now));
        placement.move(scheduledDate, folderId, displayOrder, now);
        return placements.saveAndFlush(placement);
    }

    private void requireOwnedItem(
            UUID userId, CalendarItemOrderOverride.ItemType type, UUID itemId) {
        boolean exists = switch (type) {
            case IMPORTED_EVENT -> events.findByIdAndUserId(itemId, userId)
                    .filter(event -> event.getSourceStatus() == ImportedEvent.SourceStatus.ACTIVE)
                    .isPresent();
            case PERSONAL_TODO -> todos.findByIdAndUserId(itemId, userId).isPresent();
        };
        if (!exists) throw new ResourceNotFoundException();
    }
}
