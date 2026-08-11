package com.serinder.calendar;

import java.time.Instant;
import java.time.LocalDate;
import java.util.Map;
import java.util.UUID;

public record CalendarItemResponse(
        String type,
        UUID id,
        String title,
        Instant startsAt,
        Instant originalStartsAt,
        Instant endsAt,
        boolean allDay,
        boolean completed,
        Instant completedAt,
        String color,
        UUID courseId,
        String courseName,
        boolean important,
        UUID folderId,
        String folderName,
        int displayOrder,
        Map<String, Integer> displayOrderByDate,
        LocalDate scheduledDate,
        boolean inLibrary,
        boolean userModified,
        Instant plannedStartAt,
        Instant plannedEndAt) {}
