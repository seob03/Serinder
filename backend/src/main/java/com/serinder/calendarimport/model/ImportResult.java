package com.serinder.calendarimport.model;

import java.util.List;

public record ImportResult(
        int processed,
        int created,
        int updated,
        int archived,
        int restored,
        int skipped,
        List<SkippedEvent> skippedEvents) {
    public ImportResult {
        skippedEvents = List.copyOf(skippedEvents);
    }
}
