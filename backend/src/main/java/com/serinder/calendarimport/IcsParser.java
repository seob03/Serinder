package com.serinder.calendarimport;

import com.serinder.calendarimport.model.ParsedCalendar;
import com.serinder.calendarimport.model.ParsedEvent;
import com.serinder.calendarimport.model.SkippedEvent;
import java.io.IOException;
import java.io.InputStream;
import java.time.DateTimeException;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.temporal.Temporal;
import java.util.ArrayList;
import java.util.List;
import net.fortuna.ical4j.data.CalendarBuilder;
import net.fortuna.ical4j.data.ParserException;
import net.fortuna.ical4j.model.Parameter;
import net.fortuna.ical4j.model.Property;
import net.fortuna.ical4j.model.component.VEvent;
import net.fortuna.ical4j.model.property.Categories;
import net.fortuna.ical4j.model.property.DateProperty;
import org.springframework.stereotype.Component;

@Component
public class IcsParser {
    private static final int MAX_EVENTS = 5_000;
    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private static final DateTimeFormatter ICAL_DATE_TIME = DateTimeFormatter.ofPattern("yyyyMMdd'T'HHmmss");
    private static final String UNTITLED = "제목 없는 일정";
    private static final String UNCATEGORIZED = "미분류";

    public ParsedCalendar parse(InputStream input) {
        try {
            net.fortuna.ical4j.model.Calendar calendar = new CalendarBuilder().build(input);
            List<VEvent> sourceEvents = calendar.getComponentList()
                    .getComponents(net.fortuna.ical4j.model.Component.VEVENT);
            if (sourceEvents.size() > MAX_EVENTS) {
                throw new InvalidCalendarException("EVENT_LIMIT_EXCEEDED");
            }

            List<ParsedEvent> events = new ArrayList<>(sourceEvents.size());
            List<SkippedEvent> skipped = new ArrayList<>();
            for (int index = 0; index < sourceEvents.size(); index++) {
                normalize(sourceEvents.get(index), index + 1, events, skipped);
            }
            return new ParsedCalendar(events, skipped);
        } catch (InvalidCalendarException exception) {
            throw exception;
        } catch (IOException | ParserException | DateTimeException | IllegalArgumentException exception) {
            throw new InvalidCalendarException("INVALID_ICS");
        }
    }

    private void normalize(
            VEvent event,
            int sequence,
            List<ParsedEvent> events,
            List<SkippedEvent> skipped) {
        String rawSummary = value(event, Property.SUMMARY);
        String summary = rawSummary == null || rawSummary.isBlank() ? UNTITLED : rawSummary;

        String uid = value(event, Property.UID);
        if (uid == null || uid.isBlank()) {
            skipped.add(new SkippedEvent(sequence, summary, "UID_MISSING"));
            return;
        }

        DateProperty<?> start = dateProperty(event, Property.DTSTART);
        if (start == null) {
            skipped.add(new SkippedEvent(sequence, summary, "START_MISSING"));
            return;
        }

        DateProperty<?> end = dateProperty(event, Property.DTEND);
        DateProperty<?> lastModified = dateProperty(event, Property.LAST_MODIFIED);
        boolean allDay = start.getDate() instanceof LocalDate;
        events.add(new ParsedEvent(
                uid,
                summary,
                defaultString(value(event, Property.DESCRIPTION)),
                toInstant(start),
                end == null ? null : toInstant(end),
                allDay,
                category(event),
                lastModified == null ? null : toInstant(lastModified)));
    }

    private String value(VEvent event, String propertyName) {
        return event.<Property>getProperty(propertyName)
                .map(Property::getValue)
                .orElse(null);
    }

    private DateProperty<?> dateProperty(VEvent event, String propertyName) {
        Property property = event.<Property>getProperty(propertyName).orElse(null);
        return property instanceof DateProperty<?> dateProperty ? dateProperty : null;
    }

    private String category(VEvent event) {
        List<Categories> categories = event.getCategories();
        if (categories.isEmpty() || categories.getFirst().getCategories().getTexts().isEmpty()) {
            return UNCATEGORIZED;
        }
        String first = categories.getFirst().getCategories().getTexts().iterator().next();
        return first == null || first.isBlank() ? UNCATEGORIZED : first;
    }

    private Instant toInstant(DateProperty<?> property) {
        String timeZoneId = property.<Parameter>getParameter(Parameter.TZID)
                .map(Parameter::getValue)
                .orElse(null);
        if (timeZoneId != null) {
            return LocalDateTime.parse(property.getValue(), ICAL_DATE_TIME)
                    .atZone(ZoneId.of(timeZoneId))
                    .toInstant();
        }

        Temporal value = property.getDate();
        if (value instanceof Instant instant) {
            return instant;
        }
        if (value instanceof ZonedDateTime zonedDateTime) {
            return zonedDateTime.toInstant();
        }
        if (value instanceof OffsetDateTime offsetDateTime) {
            return offsetDateTime.toInstant();
        }
        if (value instanceof LocalDateTime localDateTime) {
            return localDateTime.atZone(SEOUL).toInstant();
        }
        if (value instanceof LocalDate localDate) {
            return localDate.atStartOfDay(SEOUL).toInstant();
        }
        throw new DateTimeException("Unsupported calendar temporal value");
    }

    private String defaultString(String value) {
        return value == null ? "" : value;
    }
}
