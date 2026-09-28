package com.serinder.course;

import java.util.UUID;

public record CourseTodoProgressResponse(
        UUID courseId,
        String courseName,
        int totalCount,
        int completedCount,
        double completionRate) {}
