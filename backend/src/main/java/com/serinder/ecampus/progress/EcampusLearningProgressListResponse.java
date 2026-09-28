package com.serinder.ecampus.progress;

import java.time.Instant;
import java.util.List;

public record EcampusLearningProgressListResponse(
        boolean available,
        List<EcampusLearningProgressResponse> courses,
        Instant lastSyncedAt) {}
