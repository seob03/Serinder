package com.serinder.event;

import com.serinder.calendar.CalendarItemResponse;
import com.serinder.calendar.CalendarItemService;
import com.serinder.common.ResourceNotFoundException;
import com.serinder.course.Course;
import com.serinder.course.CourseRepository;
import java.time.Instant;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class EventStateService {
    private final EventRepository events;
    private final EventStateRepository states;
    private final CourseRepository courses;

    EventStateService(EventRepository events, EventStateRepository states, CourseRepository courses) {
        this.events = events;
        this.states = states;
        this.courses = courses;
    }

    @Transactional(readOnly = true)
    public CalendarItemResponse get(UUID userId, UUID eventId) {
        ImportedEvent event = requireEvent(userId, eventId);
        return response(userId, event);
    }

    @Transactional
    public CalendarItemResponse update(
            UUID userId, UUID eventId, Boolean completed, String note, boolean notePresent, Boolean important) {
        ImportedEvent event = requireEvent(userId, eventId);
        Instant now = Instant.now();
        EventState state = states.findByUserIdAndEventId(userId, eventId)
                .orElseGet(() -> new EventState(UUID.randomUUID(), userId, eventId, false, null, null, now));
        state.update(completed, note, notePresent, important, now);
        states.saveAndFlush(state);
        return response(userId, event);
    }

    private ImportedEvent requireEvent(UUID userId, UUID eventId) {
        return events.findByIdAndUserId(eventId, userId)
                .filter(event -> event.getSourceStatus() == ImportedEvent.SourceStatus.ACTIVE)
                .orElseThrow(ResourceNotFoundException::new);
    }

    private CalendarItemResponse response(UUID userId, ImportedEvent event) {
        Course course = courses.findByIdAndUserId(event.getCourseId(), userId)
                .orElseThrow(ResourceNotFoundException::new);
        EventState state = states.findByUserIdAndEventId(userId, event.getId()).orElse(null);
        return CalendarItemService.event(event, course, state);
    }
}
