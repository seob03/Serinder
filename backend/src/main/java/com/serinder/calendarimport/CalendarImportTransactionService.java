package com.serinder.calendarimport;

import com.serinder.calendarimport.model.ImportResult;
import com.serinder.calendarimport.model.ParsedCalendar;
import com.serinder.calendarimport.model.ParsedEvent;
import com.serinder.course.Course;
import com.serinder.course.CourseRepository;
import com.serinder.event.EventRepository;
import com.serinder.event.ImportedEvent;
import java.io.InputStream;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class CalendarImportTransactionService {
    private static final String DEFAULT_COLOR = "#2563EB";

    private final IcsParser parser;
    private final CourseRepository courses;
    private final EventRepository events;
    private final JdbcTemplate jdbc;

    CalendarImportTransactionService(
            IcsParser parser,
            CourseRepository courses,
            EventRepository events,
            JdbcTemplate jdbc) {
        this.parser = parser;
        this.courses = courses;
        this.events = events;
        this.jdbc = jdbc;
    }

    @Transactional
    public ImportResult importSnapshot(
            UUID userId,
            UUID historyId,
            InputStream input,
            MissingEventPolicy missingEventPolicy) {
        Objects.requireNonNull(missingEventPolicy, "missingEventPolicy");
        acquireLock(userId);
        ParsedCalendar calendar = parser.parse(input);
        if (calendar.events().isEmpty()) {
            throw new InvalidCalendarException("EMPTY_CALENDAR");
        }

        Map<String, ParsedEvent> snapshot = new LinkedHashMap<>();
        calendar.events().forEach(event -> snapshot.put(event.uid(), event));
        Instant now = Instant.now();
        int created = 0;
        int updated = 0;
        int restored = 0;

        for (ParsedEvent source : snapshot.values()) {
            ImportedEvent existing = events.findByUserIdAndSourceUid(userId, source.uid()).orElse(null);
            Course course = course(userId, source.category(), now);
            if (existing == null) {
                events.save(new ImportedEvent(
                        UUID.randomUUID(), userId, course.getId(), source.uid(), source.summary(),
                        source.description(), source.startsAt(), source.endsAt(), source.allDay(),
                        source.sourceLastModified(), ImportedEvent.SourceStatus.ACTIVE, historyId, now));
                created++;
                continue;
            }

            boolean wasArchived = existing.getSourceStatus() == ImportedEvent.SourceStatus.ARCHIVED;
            boolean changed = existing.applySource(
                    course.getId(), source.summary(), source.description(), source.startsAt(), source.endsAt(),
                    source.allDay(), source.sourceLastModified(), historyId, now);
            events.save(existing);
            if (wasArchived) {
                restored++;
            } else if (changed) {
                updated++;
            }
        }

        Set<String> presentUids = snapshot.keySet();
        int archived = archiveLegacyProgressStops(userId, now);
        if (missingEventPolicy == MissingEventPolicy.ARCHIVE_MISSING) {
            for (ImportedEvent existing :
                    events.findByUserIdAndSourceStatus(
                            userId, ImportedEvent.SourceStatus.ACTIVE)) {
                if (!presentUids.contains(existing.getSourceUid())) {
                    existing.archive(now);
                    events.save(existing);
                    archived++;
                }
            }
        }

        return new ImportResult(
                snapshot.size(),
                created, updated, archived, restored,
                calendar.skipped().size(), calendar.skipped());
    }

    private int archiveLegacyProgressStops(UUID userId, Instant now) {
        int archived = 0;
        for (ImportedEvent existing : events.findByUserIdAndSourceStatus(
                userId, ImportedEvent.SourceStatus.ACTIVE)) {
            if (!IcsParser.isProgressStopSummary(existing.getSummary())) continue;
            existing.archive(now);
            events.save(existing);
            archived++;
        }
        return archived;
    }

    private Course course(UUID userId, String name, Instant now) {
        String displayName = name.trim();
        String normalizedName = displayName.toLowerCase(Locale.ROOT);
        return courses.findByUserIdAndNormalizedName(userId, normalizedName)
                .orElseGet(() -> courses.save(new Course(
                        UUID.randomUUID(), userId, displayName, normalizedName, DEFAULT_COLOR, now)));
    }

    private void acquireLock(UUID userId) {
        Boolean acquired = jdbc.queryForObject(
                "select pg_try_advisory_xact_lock(hashtextextended(?, 0))",
                Boolean.class,
                userId.toString());
        if (!Boolean.TRUE.equals(acquired)) {
            throw new ConcurrentImportException();
        }
    }
}
