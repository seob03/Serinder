package com.serinder.event;

import com.serinder.auth.UserRepository;
import com.serinder.calendar.CalendarItemResponse;
import jakarta.validation.Valid;
import com.fasterxml.jackson.annotation.JsonSetter;
import jakarta.validation.constraints.Size;
import java.util.Locale;
import java.util.UUID;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/events")
class EventController {
    private final EventStateService service;
    private final UserRepository users;

    EventController(EventStateService service, UserRepository users) {
        this.service = service;
        this.users = users;
    }

    @GetMapping("/{eventId}")
    CalendarItemResponse get(@PathVariable UUID eventId, Authentication authentication) {
        return service.get(userId(authentication), eventId);
    }

    @PatchMapping("/{eventId}/state")
    CalendarItemResponse update(
            @PathVariable UUID eventId, @Valid @RequestBody StateRequest request, Authentication authentication) {
        return service.update(userId(authentication), eventId, request.completed(), request.note(),
                request.notePresent(), request.important());
    }

    private UUID userId(Authentication authentication) {
        return users.findByEmail(authentication.getName().trim().toLowerCase(Locale.ROOT))
                .orElseThrow(() -> new UsernameNotFoundException("User not found")).getId();
    }

    static final class StateRequest {
        private Boolean completed;
        @Size(max = 2000)
        private String note;
        private boolean notePresent;
        private Boolean important;

        public Boolean completed() { return completed; }
        public void setCompleted(Boolean completed) { this.completed = completed; }

        public String note() { return note; }
        @JsonSetter("note")
        public void setNote(String note) { this.note = note; this.notePresent = true; }
        public boolean notePresent() { return notePresent; }

        public Boolean important() { return important; }
        public void setImportant(Boolean important) { this.important = important; }
    }
}
