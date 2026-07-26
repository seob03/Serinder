package com.serinder.todo;

import com.serinder.auth.UserRepository;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/todo-colors")
class TodoColorController {
    private final TodoColorService service;
    private final UserRepository users;

    TodoColorController(TodoColorService service, UserRepository users) {
        this.service = service;
        this.users = users;
    }

    @GetMapping
    List<TodoColorService.Response> all(Authentication authentication) {
        return service.all(userId(authentication));
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    TodoColorService.Response create(@Valid @RequestBody CreateRequest request, Authentication authentication) {
        return service.create(userId(authentication), request.color());
    }

    @PutMapping("/reorder")
    List<TodoColorService.Response> reorder(
            @Valid @RequestBody ReorderRequest request, Authentication authentication) {
        return service.reorder(userId(authentication), request.ids());
    }

    @DeleteMapping("/{colorId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void delete(@PathVariable UUID colorId, Authentication authentication) {
        service.delete(userId(authentication), colorId);
    }

    private UUID userId(Authentication authentication) {
        return users.findByEmail(authentication.getName().trim().toLowerCase(Locale.ROOT))
                .orElseThrow(() -> new UsernameNotFoundException("User not found")).getId();
    }

    record CreateRequest(@NotNull @Pattern(regexp = "^#[0-9A-Fa-f]{6}$") String color) {}

    record ReorderRequest(@NotNull List<UUID> ids) {}
}
