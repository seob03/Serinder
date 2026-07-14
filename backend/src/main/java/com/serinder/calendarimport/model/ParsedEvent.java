package com.serinder.calendarimport.model;

import java.time.Instant;

public record ParsedEvent(
        String uid,
        String summary,
        String description,
        Instant startsAt,
        Instant endsAt,
        boolean allDay,
        String category,
        Instant sourceLastModified) {}
