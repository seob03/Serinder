package com.serinder.ecampus;

import java.time.Instant;
import java.util.UUID;

public record EcampusSyncJobResponse(
        UUID jobId,
        EcampusSyncJobType type,
        EcampusSyncJobStatus status,
        EcampusSyncStep step,
        int completedSteps,
        int totalSteps,
        long elapsedSeconds,
        Integer scheduleCount,
        Boolean autoRefreshEnabled,
        Instant lastRefreshedAt,
        Integer noticeCount,
        Boolean partial,
        String errorCode) {}
