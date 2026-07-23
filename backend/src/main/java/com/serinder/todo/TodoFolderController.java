package com.serinder.todo;

import com.serinder.auth.UserRepository;
import com.serinder.todo.TodoFolderService.TodoFolderResponse;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/todo-folders")
class TodoFolderController {
    private final TodoFolderService service;
    private final UserRepository users;

    TodoFolderController(TodoFolderService service, UserRepository users) {
        this.service = service;
        this.users = users;
    }

    @GetMapping
    List<TodoFolderResponse> all(Authentication authentication) {
        return service.all(userId(authentication));
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    TodoFolderResponse create(@Valid @RequestBody CreateRequest request, Authentication authentication) {
        return service.create(userId(authentication), request.name());
    }

    @PatchMapping("/{folderId}")
    TodoFolderResponse update(
            @PathVariable UUID folderId,
            @Valid @RequestBody UpdateRequest request,
            Authentication authentication) {
        return service.update(userId(authentication), folderId, request.name(), request.collapsed());
    }

    @PostMapping("/reorder")
    List<TodoFolderResponse> reorder(@Valid @RequestBody ReorderRequest request, Authentication authentication) {
        return service.reorder(userId(authentication), request.folderIds());
    }

    @DeleteMapping("/{folderId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void delete(@PathVariable UUID folderId, Authentication authentication) {
        service.delete(userId(authentication), folderId);
    }

    private UUID userId(Authentication authentication) {
        return users.findByEmail(authentication.getName().trim().toLowerCase(Locale.ROOT))
                .orElseThrow(() -> new UsernameNotFoundException("User not found")).getId();
    }

    record CreateRequest(@NotBlank @Size(max = 200) String name) {}

    record UpdateRequest(
            @Size(min = 1, max = 200) @Pattern(regexp = ".*\\S.*") String name,
            Boolean collapsed) {}

    record ReorderRequest(@jakarta.validation.constraints.NotNull List<UUID> folderIds) {}
}
