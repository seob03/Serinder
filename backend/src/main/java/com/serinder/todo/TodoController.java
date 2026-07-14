package com.serinder.todo;

import com.serinder.auth.UserRepository;
import com.serinder.calendar.CalendarItemResponse;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.time.Instant;
import java.util.Locale;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/todos")
class TodoController {
    private final TodoService service;
    private final UserRepository users;

    TodoController(TodoService service, UserRepository users) {
        this.service = service;
        this.users = users;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    CalendarItemResponse create(@Valid @RequestBody CreateRequest request, Authentication authentication) {
        return service.create(userId(authentication), request.title(), request.note(), request.dueAt(), request.allDay());
    }

    @PatchMapping("/{todoId}")
    CalendarItemResponse update(
            @PathVariable UUID todoId, @Valid @RequestBody UpdateRequest request, Authentication authentication) {
        return service.update(userId(authentication), todoId, request.title(), request.note(), request.dueAt(),
                request.allDay(), request.completed());
    }

    @DeleteMapping("/{todoId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void delete(@PathVariable UUID todoId, Authentication authentication) {
        service.delete(userId(authentication), todoId);
    }

    private UUID userId(Authentication authentication) {
        return users.findByEmail(authentication.getName().trim().toLowerCase(Locale.ROOT))
                .orElseThrow(() -> new UsernameNotFoundException("User not found")).getId();
    }

    record CreateRequest(
            @NotBlank @Size(max = 200) String title,
            @Size(max = 2000) String note,
            @NotNull Instant dueAt,
            @NotNull Boolean allDay) {}

    record UpdateRequest(
            @Size(min = 1, max = 200) @Pattern(regexp = ".*\\S.*") String title,
            @Size(max = 2000) String note,
            Instant dueAt,
            Boolean allDay,
            Boolean completed) {}
}
