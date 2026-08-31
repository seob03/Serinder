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
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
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
    private static final Pattern PROGRESS_MARKER = Pattern.compile(
            "^(.*?)(?:\\s+progress\\s+(start|stop))\\s*$",
            Pattern.CASE_INSENSITIVE);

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
            return new ParsedCalendar(mergeProgressEvents(events), skipped);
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

    static boolean isProgressStopSummary(String summary) {
        ProgressMarker marker = progressMarker(summary);
        return marker != null && marker.kind() == ProgressKind.STOP;
    }

    private List<ParsedEvent> mergeProgressEvents(List<ParsedEvent> events) {
        Map<ProgressKey, List<ParsedEvent>> starts = new LinkedHashMap<>();
        Map<ProgressKey, List<ParsedEvent>> stops = new LinkedHashMap<>();
        Map<ParsedEvent, ProgressMarker> markers = new LinkedHashMap<>();

        for (ParsedEvent event : events) {
            ProgressMarker marker = progressMarker(event.summary());
            if (marker == null) continue;
            ProgressKey key = new ProgressKey(
                    keyPart(event.category()), keyPart(marker.baseSummary()));
            markers.put(event, marker);
            if (marker.kind() == ProgressKind.START) {
                starts.computeIfAbsent(key, ignored -> new ArrayList<>()).add(event);
            } else {
                stops.computeIfAbsent(key, ignored -> new ArrayList<>()).add(event);
            }
        }

        Map<String, ParsedEvent> mergedStarts = new LinkedHashMap<>();
        for (Map.Entry<ProgressKey, List<ParsedEvent>> entry : starts.entrySet()) {
            List<ParsedEvent> orderedStarts = entry.getValue().stream()
                    .sorted(Comparator.comparing(ParsedEvent::startsAt)
                            .thenComparing(ParsedEvent::uid))
                    .toList();
            List<ParsedEvent> orderedStops = stops.getOrDefault(entry.getKey(), List.of()).stream()
                    .sorted(Comparator.comparing(ParsedEvent::startsAt)
                            .thenComparing(ParsedEvent::uid))
                    .toList();

            int stopIndex = 0;
            for (ParsedEvent start : orderedStarts) {
                while (stopIndex < orderedStops.size()
                        && orderedStops.get(stopIndex).startsAt().isBefore(start.startsAt())) {
                    stopIndex++;
                }
                if (stopIndex >= orderedStops.size()) {
                    mergedStarts.put(start.uid(), start);
                    continue;
                }

                ParsedEvent stop = orderedStops.get(stopIndex++);
                mergedStarts.put(start.uid(), withProgressDeadline(start, progressDeadline(stop)));
            }
        }

        List<ParsedEvent> result = new ArrayList<>(events.size());
        for (ParsedEvent event : events) {
            ProgressMarker marker = markers.get(event);
            if (marker != null && marker.kind() == ProgressKind.STOP) continue;
            result.add(marker == null
                    ? event
                    : mergedStarts.getOrDefault(event.uid(), event));
        }
        return result;
    }

    private ParsedEvent withProgressDeadline(ParsedEvent start, Instant deadline) {
        return new ParsedEvent(
                start.uid(), start.summary(), start.description(), start.startsAt(), deadline,
                start.allDay(), start.category(), start.sourceLastModified());
    }

    private Instant progressDeadline(ParsedEvent stop) {
        Instant stopEnd = stop.endsAt() == null ? stop.startsAt() : stop.endsAt();
        if (!stop.allDay()) return stopEnd;

        // VALUE=DATE uses an exclusive DTEND boundary, so retain it for the inclusive D-day.
        LocalDate deadlineDate = stop.endsAt() != null && stop.endsAt().isAfter(stop.startsAt())
                ? seoulDate(stop.endsAt()).minusDays(1)
                : seoulDate(stop.startsAt());
        return deadlineDate.plusDays(1).atStartOfDay(SEOUL).toInstant();
    }

    private static LocalDate seoulDate(Instant instant) {
        return instant.atZone(SEOUL).toLocalDate();
    }

    private static ProgressMarker progressMarker(String summary) {
        if (summary == null) return null;
        Matcher matcher = PROGRESS_MARKER.matcher(summary.trim());
        if (!matcher.matches()) return null;
        ProgressKind kind = "start".equalsIgnoreCase(matcher.group(2))
                ? ProgressKind.START : ProgressKind.STOP;
        return new ProgressMarker(matcher.group(1).trim(), kind);
    }

    private static String keyPart(String value) {
        return value == null ? "" : value.trim().replaceAll("\\s+", " ").toLowerCase(Locale.ROOT);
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
        if (categories.isEmpty() || categories.get(0).getCategories().getTexts().isEmpty()) {
            return UNCATEGORIZED;
        }
        String first = categories.get(0).getCategories().getTexts().iterator().next();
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

    private enum ProgressKind { START, STOP }

    private record ProgressKey(String category, String baseSummary) {}

    private record ProgressMarker(String baseSummary, ProgressKind kind) {}
}
