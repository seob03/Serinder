package com.serinder.todo;

import com.serinder.calendar.CalendarItemOrderOverride;
import com.serinder.calendar.CalendarItemPlacementRepository;
import com.serinder.common.ResourceNotFoundException;
import java.time.Instant;
import java.util.HashSet;
import java.util.List;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class TodoFolderService {
    private final TodoFolderRepository folders;
    private final TodoRepository todos;
    private final TodoDeletionService deletionService;
    private final CalendarItemPlacementRepository placements;

    TodoFolderService(
            TodoFolderRepository folders,
            TodoRepository todos,
            TodoDeletionService deletionService,
            CalendarItemPlacementRepository placements) {
        this.folders = folders;
        this.todos = todos;
        this.deletionService = deletionService;
        this.placements = placements;
    }

    @Transactional(readOnly = true)
    public List<TodoFolderResponse> all(UUID userId) {
        return folders.findAllByUserIdOrderByDisplayOrderAscNameAsc(userId).stream()
                .map(TodoFolderResponse::from)
                .toList();
    }

    @Transactional
    public TodoFolderResponse create(UUID userId, String name) {
        Instant now = Instant.now();
        int displayOrder = folders.findAllByUserIdOrderByDisplayOrderAscNameAsc(userId).stream()
                .mapToInt(TodoFolder::getDisplayOrder)
                .max()
                .orElse(-1) + 1;
        TodoFolder folder = new TodoFolder(UUID.randomUUID(), userId, name.trim(), displayOrder, now);
        return TodoFolderResponse.from(folders.saveAndFlush(folder));
    }

    @Transactional
    public TodoFolderResponse update(UUID userId, UUID folderId, String name, Boolean collapsed) {
        TodoFolder folder = require(userId, folderId);
        folder.update(name == null ? null : name.trim(), collapsed, Instant.now());
        return TodoFolderResponse.from(folders.saveAndFlush(folder));
    }

    @Transactional
    public void delete(UUID userId, UUID folderId) {
        require(userId, folderId);
        var userPlacements = placements.findByUserId(userId);
        boolean containsImportedEvent = userPlacements.stream()
                .anyMatch(placement -> folderId.equals(placement.getFolderId())
                        && placement.getItemType() == CalendarItemOrderOverride.ItemType.IMPORTED_EVENT);
        if (containsImportedEvent) {
            throw new ResponseStatusException(
                    HttpStatus.CONFLICT,
                    "Imported campus events must be removed from the folder before deleting it");
        }
        var placementByTodo = userPlacements.stream()
                .filter(placement -> placement.getItemType()
                        == CalendarItemOrderOverride.ItemType.PERSONAL_TODO)
                .collect(Collectors.toMap(placement -> placement.getItemId(), Function.identity()));
        todos.findByUserId(userId).stream()
                .filter(todo -> {
                    var placement = placementByTodo.get(todo.getId());
                    UUID effectiveFolder = placement == null
                            ? todo.getFolderId()
                            : placement.getFolderId();
                    return folderId.equals(effectiveFolder);
                })
                .forEach(todo -> deletionService.delete(userId, todo));
        todos.clearStoredFolder(userId, folderId);
        placements.clearFolder(userId, folderId);
        folders.deleteByIdAndUserId(folderId, userId);
    }

    @Transactional
    public List<TodoFolderResponse> reorder(UUID userId, List<UUID> folderIds) {
        List<TodoFolder> owned = folders.findAllByUserIdOrderByDisplayOrderAscNameAsc(userId);
        if (folderIds.size() != owned.size() || new HashSet<>(folderIds).size() != folderIds.size()
                || !new HashSet<>(folderIds).equals(owned.stream().map(TodoFolder::getId)
                        .collect(java.util.stream.Collectors.toSet()))) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Folder order must contain every owned folder once");
        }
        var byId = owned.stream().collect(java.util.stream.Collectors.toMap(TodoFolder::getId, folder -> folder));
        Instant now = Instant.now();
        for (int index = 0; index < folderIds.size(); index++) {
            byId.get(folderIds.get(index)).reorder(index, now);
        }
        return folders.saveAllAndFlush(folderIds.stream().map(byId::get).toList()).stream()
                .map(TodoFolderResponse::from)
                .toList();
    }

    private TodoFolder require(UUID userId, UUID folderId) {
        return folders.findByIdAndUserId(folderId, userId).orElseThrow(ResourceNotFoundException::new);
    }

    public record TodoFolderResponse(UUID id, String name, boolean collapsed, int displayOrder) {
        static TodoFolderResponse from(TodoFolder folder) {
            return new TodoFolderResponse(folder.getId(), folder.getName(), folder.isCollapsed(), folder.getDisplayOrder());
        }
    }
}
