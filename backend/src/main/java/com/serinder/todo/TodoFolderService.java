package com.serinder.todo;

import com.serinder.common.ResourceNotFoundException;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class TodoFolderService {
    private final TodoFolderRepository folders;
    private final TodoRepository todos;

    TodoFolderService(TodoFolderRepository folders, TodoRepository todos) {
        this.folders = folders;
        this.todos = todos;
    }

    @Transactional(readOnly = true)
    public List<TodoFolderResponse> all(UUID userId) {
        return folders.findAllByUserIdOrderByNameAsc(userId).stream()
                .map(TodoFolderResponse::from)
                .toList();
    }

    @Transactional
    public TodoFolderResponse create(UUID userId, String name) {
        Instant now = Instant.now();
        TodoFolder folder = new TodoFolder(UUID.randomUUID(), userId, name.trim(), now);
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
        todos.clearFolder(userId, folderId);
        folders.deleteByIdAndUserId(folderId, userId);
    }

    private TodoFolder require(UUID userId, UUID folderId) {
        return folders.findByIdAndUserId(folderId, userId).orElseThrow(ResourceNotFoundException::new);
    }

    public record TodoFolderResponse(UUID id, String name, boolean collapsed) {
        static TodoFolderResponse from(TodoFolder folder) {
            return new TodoFolderResponse(folder.getId(), folder.getName(), folder.isCollapsed());
        }
    }
}
