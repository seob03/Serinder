package com.serinder.calendar;

import com.serinder.auth.UserRepository;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.bind.annotation.ResponseStatus;

@RestController
@RequestMapping("/api/calendar-items")
class CalendarItemController {
    private final CalendarItemService service;
    private final CalendarItemOrderService orderService;
    private final UserRepository users;

    CalendarItemController(
            CalendarItemService service, CalendarItemOrderService orderService, UserRepository users) {
        this.service = service;
        this.orderService = orderService;
        this.users = users;
    }

    @GetMapping
    List<CalendarItemResponse> items(
            @RequestParam Instant from,
            @RequestParam Instant to,
            @RequestParam(required = false) Set<UUID> courseIds,
            @RequestParam(defaultValue = "true") boolean includeCompleted,
            Authentication authentication) {
        UUID userId = users.findByEmail(authentication.getName().trim().toLowerCase(Locale.ROOT))
                .orElseThrow(() -> new UsernameNotFoundException("User not found")).getId();
        return service.items(userId, from, to, courseIds == null ? Set.of() : courseIds, includeCompleted);
    }

    @PostMapping("/reorder")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void reorder(
            @Valid @RequestBody ReorderRequest request, Authentication authentication) {
        orderService.reorder(userId(authentication), request.date(), request.items().stream()
                .map(item -> new CalendarItemOrderService.ReorderItem(
                        item.type(), item.id(), item.displayOrder()))
                .toList());
    }

    private UUID userId(Authentication authentication) {
        return users.findByEmail(authentication.getName().trim().toLowerCase(Locale.ROOT))
                .orElseThrow(() -> new UsernameNotFoundException("User not found")).getId();
    }

    record ReorderRequest(
            @NotNull LocalDate date,
            @NotEmpty List<@Valid ReorderItemRequest> items) {}

    record ReorderItemRequest(
            @NotNull CalendarItemOrderOverride.ItemType type,
            @NotNull UUID id,
            @NotNull @Min(0) Integer displayOrder) {}
}
