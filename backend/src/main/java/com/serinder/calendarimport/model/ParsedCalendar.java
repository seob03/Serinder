package com.serinder.calendarimport.model;

import java.util.List;

public record ParsedCalendar(List<ParsedEvent> events, List<SkippedEvent> skipped) {
    public ParsedCalendar {
        events = List.copyOf(events);
        skipped = List.copyOf(skipped);
    }
}
