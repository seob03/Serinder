package com.serinder.ecampus.progress;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import java.time.Instant;
import java.util.Objects;
import java.util.UUID;

@Entity
@Table(
        name = "ecampus_learning_progress",
        uniqueConstraints = @UniqueConstraint(columnNames = {"user_id", "external_course_id"}))
class EcampusLearningProgressSnapshot {
    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "external_course_id", nullable = false, length = 255)
    private String externalCourseId;

    @Column(name = "course_name", nullable = false, length = 255)
    private String courseName;

    @Column(name = "my_rate", nullable = false)
    private double myRate;

    @Column(name = "high_rate", nullable = false)
    private double highRate;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected EcampusLearningProgressSnapshot() {}

    EcampusLearningProgressSnapshot(
            UUID id,
            UUID userId,
            String externalCourseId,
            String courseName,
            double myRate,
            double highRate,
            Instant updatedAt) {
        this.id = Objects.requireNonNull(id);
        this.userId = Objects.requireNonNull(userId);
        EcampusLearningProgress progress = new EcampusLearningProgress(
                externalCourseId, courseName, myRate, highRate);
        this.externalCourseId = progress.externalCourseId();
        this.courseName = progress.courseName();
        this.myRate = progress.myRate();
        this.highRate = progress.highRate();
        this.updatedAt = Objects.requireNonNull(updatedAt);
    }

    String getExternalCourseId() { return externalCourseId; }
    String getCourseName() { return courseName; }
    double getMyRate() { return myRate; }
    double getHighRate() { return highRate; }
}
