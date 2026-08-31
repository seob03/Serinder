package com.serinder.calendarimport;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.serinder.calendarimport.model.ParsedCalendar;
import com.serinder.calendarimport.model.ParsedEvent;
import com.serinder.calendarimport.model.SkippedEvent;
import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import org.junit.jupiter.api.Test;

class IcsParserTest {
    private final IcsParser parser = new IcsParser();

    @Test
    void parsesSanitizedMoodleUtcEventIntoInstant() {
        ParsedCalendar result = parser.parse(resource("/icalexport.ics"));

        ParsedEvent event = result.events().get(0);
        assertThat(event.uid()).isEqualTo("224726@ecampus.sejong.ac.kr");
        assertThat(event.category()).isEqualTo("[2026-1] 온라인학습법특강");
        assertThat(event.startsAt()).isEqualTo(Instant.parse("2026-07-31T14:59:00Z"));
        assertThat(event.sourceLastModified()).isEqualTo(Instant.parse("2026-07-01T00:00:00Z"));
        assertThat(result.skipped()).isEmpty();
    }

    @Test
    void mergesProgressStartAndStopIntoOneEventUsingStopAsDeadline() {
        String content = calendar(event("""
                        UID:progress-stop
                        SUMMARY:자료구조 과제 Progress stop
                        CATEGORIES:자료구조
                        DTSTART:20260810T000000Z
                        DTEND:20260810T000100Z
                        """) + event("""
                        UID:progress-start
                        SUMMARY:자료구조 과제 Progress start
                        CATEGORIES:자료구조
                        DTSTART:20260801T000000Z
                        DTEND:20260801T010000Z
                        """));

        ParsedCalendar result = parser.parse(bytes(content));

        assertThat(result.events()).singleElement().satisfies(event -> {
            assertThat(event.uid()).isEqualTo("progress-start");
            assertThat(event.summary()).isEqualTo("자료구조 과제 Progress start");
            assertThat(event.startsAt()).isEqualTo(Instant.parse("2026-08-01T00:00:00Z"));
            assertThat(event.endsAt()).isEqualTo(Instant.parse("2026-08-10T00:01:00Z"));
        });
    }

    @Test
    void keepsInclusiveDeadlineForDateOnlyProgressStop() {
        String content = calendar(event("""
                        UID:progress-stop-date-only
                        SUMMARY:자료구조 과제 Progress stop
                        CATEGORIES:자료구조
                        DTSTART;VALUE=DATE:20260810
                        DTEND;VALUE=DATE:20260811
                        """) + event("""
                        UID:progress-start-date-only
                        SUMMARY:자료구조 과제 Progress start
                        CATEGORIES:자료구조
                        DTSTART;VALUE=DATE:20260801
                        DTEND;VALUE=DATE:20260802
                        """));

        ParsedEvent event = parser.parse(bytes(content)).events().get(0);

        assertThat(event.allDay()).isTrue();
        assertThat(event.endsAt()).isEqualTo(Instant.parse("2026-08-10T15:00:00Z"));
    }

    @Test
    void mergesProgressMarkersEvenWhenTheyReuseTheSameUid() {
        String content = calendar(event("""
                        UID:progress-same-uid
                        SUMMARY:자료구조 과제 Progress stop
                        CATEGORIES:자료구조
                        DTSTART:20260810T000000Z
                        DTEND:20260810T000100Z
                        """) + event("""
                        UID:progress-same-uid
                        SUMMARY:자료구조 과제 Progress start
                        CATEGORIES:자료구조
                        DTSTART:20260801T000000Z
                        DTEND:20260801T010000Z
                        """));

        ParsedCalendar result = parser.parse(bytes(content));

        assertThat(result.events()).singleElement().satisfies(event -> {
            assertThat(event.summary()).isEqualTo("자료구조 과제 Progress start");
            assertThat(event.endsAt()).isEqualTo(Instant.parse("2026-08-10T00:01:00Z"));
        });
    }

    @Test
    void acceptsZeroDurationProgressStop() {
        String content = calendar(event("""
                        UID:progress-zero-duration
                        SUMMARY:자료구조 과제 Progress stop
                        CATEGORIES:자료구조
                        DTSTART:20260810T000000Z
                        DTEND:20260810T000000Z
                        """));

        ParsedCalendar result = parser.parse(bytes(content));

        assertThat(result.events()).isEmpty();
        assertThat(result.skipped()).isEmpty();
    }

    @Test
    void unfoldsLinesAndUnescapesCategoryCommas() {
        ParsedEvent event = parser.parse(bytes(calendar(event("""
                UID:folded
                SUMMARY:A long summary that is
                 continued
                DESCRIPTION:first line\\nsecond line
                CATEGORIES:Course\\, Section,Ignored
                DTSTART:20260731T145900Z
                """)))).events().get(0);

        assertThat(event.summary()).isEqualTo("A long summary that iscontinued");
        assertThat(event.description()).isEqualTo("first line\nsecond line");
        assertThat(event.category()).isEqualTo("Course, Section");
    }

    @Test
    void convertsSeoulTzidDateTimeToInstant() {
        ParsedEvent event = parser.parse(bytes(calendar(event("""
                UID:seoul-time
                SUMMARY:Seoul event
                DTSTART;TZID=Asia/Seoul:20260801T090000
                DTEND;TZID=Asia/Seoul:20260801T103000
                """)))).events().get(0);

        assertThat(event.startsAt()).isEqualTo(Instant.parse("2026-08-01T00:00:00Z"));
        assertThat(event.endsAt()).isEqualTo(Instant.parse("2026-08-01T01:30:00Z"));
        assertThat(event.allDay()).isFalse();
    }

    @Test
    void convertsDateOnlyValueFromSeoulBoundaryAndMarksAllDay() {
        ParsedEvent event = parser.parse(bytes(calendar(event("""
                UID:all-day
                SUMMARY:All day event
                DTSTART;VALUE=DATE:20260801
                DTEND;VALUE=DATE:20260802
                """)))).events().get(0);

        assertThat(event.startsAt()).isEqualTo(Instant.parse("2026-07-31T15:00:00Z"));
        assertThat(event.endsAt()).isEqualTo(Instant.parse("2026-08-01T15:00:00Z"));
        assertThat(event.allDay()).isTrue();
    }

    @Test
    void appliesDefaultsAndAllowsMissingEndAndLastModified() {
        ParsedEvent event = parser.parse(bytes(calendar(event("""
                UID:minimal
                SUMMARY:\s\s\s
                DTSTART:20260731T145900Z
                """)))).events().get(0);

        assertThat(event.summary()).isEqualTo("제목 없는 일정");
        assertThat(event.description()).isEmpty();
        assertThat(event.category()).isEqualTo("미분류");
        assertThat(event.endsAt()).isNull();
        assertThat(event.sourceLastModified()).isNull();
    }

    @Test
    void skipsEventWithoutUidAndReportsReasonAndSequence() {
        ParsedCalendar result = parser.parse(bytes(calendar(event("""
                SUMMARY:No uid
                DTSTART:20260731T145900Z
                """))));

        assertThat(result.events()).isEmpty();
        assertThat(result.skipped())
                .containsExactly(new SkippedEvent(1, "No uid", "UID_MISSING"));
    }

    @Test
    void skipsEventWithoutStartAndReportsReason() {
        ParsedCalendar result = parser.parse(bytes(calendar(event("""
                UID:no-start
                SUMMARY:No start
                """))));

        assertThat(result.events()).isEmpty();
        assertThat(result.skipped()).extracting(SkippedEvent::reason)
                .containsExactly("START_MISSING");
    }

    @Test
    void wrapsMalformedCalendarSyntax() {
        assertThatThrownBy(() -> parser.parse(bytes("not an iCalendar document")))
                .isInstanceOf(InvalidCalendarException.class)
                .hasMessage("INVALID_ICS");
    }

    @Test
    void rejectsMoreThanFiveThousandEvents() {
        StringBuilder body = new StringBuilder("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//limit-test//EN\r\n");
        for (int i = 0; i < 5_001; i++) {
            body.append("BEGIN:VEVENT\r\nUID:event-").append(i)
                    .append("\r\nSUMMARY:Event\r\nDTSTART:20260731T145900Z\r\nEND:VEVENT\r\n");
        }
        body.append("END:VCALENDAR\r\n");

        assertThatThrownBy(() -> parser.parse(bytes(body.toString())))
                .isInstanceOf(InvalidCalendarException.class);
    }

    private InputStream resource(String path) {
        InputStream stream = getClass().getResourceAsStream(path);
        if (stream == null) {
            throw new IllegalStateException("Missing test resource: " + path);
        }
        return stream;
    }

    private InputStream bytes(String value) {
        return new ByteArrayInputStream(value.getBytes(StandardCharsets.UTF_8));
    }

    private String calendar(String events) {
        return """
                BEGIN:VCALENDAR
                VERSION:2.0
                PRODID:-//parser-test//EN
                %sEND:VCALENDAR
                """.formatted(events).replace("\n", "\r\n");
    }

    private String event(String properties) {
        return """
                BEGIN:VEVENT
                %sEND:VEVENT
                """.formatted(properties);
    }
}
