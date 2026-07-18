package com.serinder.calendarsubscription;

import com.serinder.auth.UserRepository;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.util.Locale;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/calendar-subscriptions")
class CalendarSubscriptionController {
    private final CalendarSubscriptionService subscriptions;
    private final UserRepository users;

    CalendarSubscriptionController(CalendarSubscriptionService subscriptions, UserRepository users) {
        this.subscriptions = subscriptions;
        this.users = users;
    }

    @GetMapping
    CalendarSubscriptionResponse get(Authentication authentication) {
        return subscriptions.get(userId(authentication));
    }

    @PutMapping
    CalendarSubscriptionResponse save(
            @Valid @RequestBody SaveRequest request, Authentication authentication) {
        return subscriptions.save(userId(authentication), request.url());
    }

    @DeleteMapping
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void delete(Authentication authentication) {
        subscriptions.delete(userId(authentication));
    }

    @PostMapping("/refresh")
    CalendarSubscriptionResponse refresh(Authentication authentication) {
        return subscriptions.refresh(userId(authentication));
    }

    private UUID userId(Authentication authentication) {
        String email = authentication.getName().trim().toLowerCase(Locale.ROOT);
        return users.findByEmail(email)
                .orElseThrow(() -> new UsernameNotFoundException("User not found"))
                .getId();
    }

    record SaveRequest(
            @NotBlank(message = "URL is required")
            @Size(max = 4096, message = "URL must be 4096 characters or fewer")
            String url) {}
}
