package com.serinder.calendar;

import com.serinder.common.RequestValidationException;
import com.serinder.common.ResourceNotFoundException;
import com.serinder.event.EventRepository;
import com.serinder.event.ImportedEvent;
import com.serinder.todo.TodoFolderRepository;
import com.serinder.todo.TodoRepository;
import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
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

    @Transactional
    public void reorderLibrary(UUID userId, UUID folderId, List<LibraryReorderItem> items) {
        if (folderId != null && folders.findByIdAndUserId(folderId, userId).isEmpty()) {
            throw new ResourceNotFoundException();
        }
        Set<String> itemKeys = new HashSet<>();
        Set<Integer> displayOrders = new HashSet<>();
        for (LibraryReorderItem item : items) {
            String itemKey = item.type() + ":" + item.id();
            if (!itemKeys.add(itemKey) || !displayOrders.add(item.displayOrder())) {
                throw new RequestValidationException(
                        "INVALID_LIBRARY_ORDER", "library items and display orders must be unique");
            }
        }

        Instant now = Instant.now();
        List<CalendarItemPlacement> reordered = new ArrayList<>(items.size());
        for (LibraryReorderItem item : items) {
            requireOwnedItem(userId, item.type(), item.id());
            CalendarItemPlacement placement = placements
                    .findByUserIdAndItemTypeAndItemId(userId, item.type(), item.id())
                    .orElseGet(() -> new CalendarItemPlacement(
                            UUID.randomUUID(), userId, item.type(), item.id(), now));
            placement.move(null, folderId, item.displayOrder(), now);
            reordered.add(placement);
        }
        placements.saveAllAndFlush(reordered);
    }

    public record LibraryReorderItem(
            CalendarItemOrderOverride.ItemType type, UUID id, int displayOrder) {}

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
