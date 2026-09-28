package com.serinder.ecampus;

import java.time.Instant;

public record EcampusScheduleConnectionResponse(
        int scheduleCount,
        boolean autoRefreshEnabled,
        Instant lastRefreshedAt,
        boolean learningProgressAvailable,
        int learningProgressCourseCount) {
    public EcampusScheduleConnectionResponse(
            int scheduleCount, boolean autoRefreshEnabled, Instant lastRefreshedAt) {
        this(scheduleCount, autoRefreshEnabled, lastRefreshedAt, false, 0);
    }
}
