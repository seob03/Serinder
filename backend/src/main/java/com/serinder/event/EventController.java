package com.serinder.event;

import com.serinder.auth.UserRepository;
import com.serinder.calendar.CalendarItemOrderOverride;
import com.serinder.calendar.CalendarItemResponse;
import com.serinder.calendar.CalendarItemService;
import jakarta.validation.Valid;
import com.fasterxml.jackson.annotation.JsonSetter;
import jakarta.validation.constraints.Size;
import java.util.Locale;
import java.util.UUID;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.ResponseStatus;

@RestController
@RequestMapping("/api/events")
class EventController {
    private final EventStateService service;
    private final EventService events;
    private final CalendarItemService calendarItems;
    private final UserRepository users;

    EventController(
            EventStateService service,
            EventService events,
            CalendarItemService calendarItems,
            UserRepository users) {
        this.service = service;
        this.events = events;
        this.calendarItems = calendarItems;
        this.users = users;
    }

    @DeleteMapping("/{eventId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void delete(@PathVariable UUID eventId, Authentication authentication) {
        events.delete(userId(authentication), eventId);
    }

    @GetMapping("/{eventId}")
    CalendarItemResponse get(@PathVariable UUID eventId, Authentication authentication) {
        return calendarItems.item(
                userId(authentication), CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, eventId);
    }

    @PatchMapping("/{eventId}/state")
    CalendarItemResponse update(
            @PathVariable UUID eventId, @Valid @RequestBody StateRequest request, Authentication authentication) {
        UUID userId = userId(authentication);
        service.update(userId, eventId, request.completed(), request.note(),
                request.notePresent(), request.important());
        return calendarItems.item(
                userId, CalendarItemOrderOverride.ItemType.IMPORTED_EVENT, eventId);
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
