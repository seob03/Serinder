package com.serinder.calendar;

import com.serinder.auth.UserRepository;
import java.time.Instant;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/calendar-items")
class CalendarItemController {
    private final CalendarItemService service;
    private final UserRepository users;

    CalendarItemController(CalendarItemService service, UserRepository users) {
        this.service = service;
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
}
