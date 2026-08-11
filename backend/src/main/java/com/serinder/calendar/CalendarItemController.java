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
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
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
    private final CalendarItemPlacementService placementService;
    private final UserRepository users;

    CalendarItemController(
            CalendarItemService service,
            CalendarItemOrderService orderService,
            CalendarItemPlacementService placementService,
            UserRepository users) {
        this.service = service;
        this.orderService = orderService;
        this.placementService = placementService;
        this.users = users;
    }

    @GetMapping("/library")
    List<CalendarItemResponse> library(Authentication authentication) {
        return service.library(userId(authentication));
    }

    @PatchMapping("/{type}/{itemId}/placement")
    CalendarItemResponse move(
            @PathVariable CalendarItemOrderOverride.ItemType type,
            @PathVariable UUID itemId,
            @Valid @RequestBody PlacementRequest request,
            Authentication authentication) {
        UUID userId = userId(authentication);
        placementService.move(
                userId, type, itemId, request.scheduledDate(), request.folderId(), request.displayOrder());
        return service.item(userId, type, itemId);
    }

    @PatchMapping("/{type}/{itemId}/schedule")
    CalendarItemResponse schedule(
            @PathVariable CalendarItemOrderOverride.ItemType type,
            @PathVariable UUID itemId,
            @RequestBody ScheduleRequest request,
            Authentication authentication) {
        UUID userId = userId(authentication);
        placementService.schedule(
                userId, type, itemId, request.plannedStartAt(), request.plannedEndAt());
        return service.item(userId, type, itemId);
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

    @PostMapping("/library/reorder")
    List<CalendarItemResponse> reorderLibrary(
            @Valid @RequestBody LibraryReorderRequest request, Authentication authentication) {
        UUID userId = userId(authentication);
        placementService.reorderLibrary(userId, request.folderId(), request.items().stream()
                .map(item -> new CalendarItemPlacementService.LibraryReorderItem(
                        item.type(), item.id(), item.displayOrder()))
                .toList());
        return service.library(userId);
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

    record LibraryReorderRequest(
            UUID folderId,
            @NotEmpty List<@Valid ReorderItemRequest> items) {}

    record PlacementRequest(
            LocalDate scheduledDate,
            UUID folderId,
            @NotNull @Min(0) Integer displayOrder) {}

    record ScheduleRequest(Instant plannedStartAt, Instant plannedEndAt) {}
}
