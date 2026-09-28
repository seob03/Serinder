package com.serinder.ecampus;

import java.time.Instant;

public record EcampusScheduleConnectionResponse(
        int scheduleCount, boolean autoRefreshEnabled, Instant lastRefreshedAt) {}
