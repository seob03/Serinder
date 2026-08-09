package com.serinder.ecampus;

import java.time.Instant;

public record EcampusNoticeResponse(
        String id,
        String courseId,
        String courseName,
        String title,
        String body,
        String author,
        Instant publishedAt,
        String sourceUrl) {}
