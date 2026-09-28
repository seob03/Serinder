package com.serinder.ecampus.progress;

import java.util.Objects;

public record EcampusLearningProgress(
        String externalCourseId,
        String courseName,
        double myRate,
        double highRate) {
    public EcampusLearningProgress {
        externalCourseId = requireText(externalCourseId);
        courseName = requireText(courseName);
        requireRate(myRate);
        requireRate(highRate);
    }

    private static String requireText(String value) {
        String normalized = Objects.requireNonNull(value).strip();
        if (normalized.isEmpty()) {
            throw new IllegalArgumentException("value must not be blank");
        }
        return normalized;
    }

    private static void requireRate(double value) {
        if (!Double.isFinite(value) || value < 0 || value > 100) {
            throw new IllegalArgumentException("rate must be between 0 and 100");
        }
    }
}
