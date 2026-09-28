package com.serinder.ecampus.progress;

public record EcampusLearningProgressResponse(
        String courseId,
        String courseName,
        double myRate,
        double highRate,
        double achievementRate) {}
