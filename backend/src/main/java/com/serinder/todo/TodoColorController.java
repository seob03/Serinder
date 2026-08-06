package com.serinder.todo;

import com.serinder.auth.UserRepository;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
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
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PatchMapping;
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
        return service.create(userId(authentication), request.label(), request.color());
    }

    @PatchMapping("/{colorId}")
    TodoColorService.Response update(
            @PathVariable UUID colorId,
            @Valid @RequestBody CreateRequest request,
            Authentication authentication) {
        return service.update(userId(authentication), colorId, request.label(), request.color());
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

    record CreateRequest(
            @NotBlank @Size(max = 100) String label,
            @NotNull @Pattern(regexp = "^#[0-9A-Fa-f]{6}$") String color) {}
}
