package com.serinder.ecampus;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import java.time.Instant;
import java.util.Objects;
import java.util.UUID;
import org.hibernate.annotations.DynamicUpdate;

@Entity
@DynamicUpdate
@Table(
        name = "ecampus_course_mappings",
        uniqueConstraints = @UniqueConstraint(columnNames = {"user_id", "external_course_id"}))
public class EcampusCourseMapping {
    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "external_course_id", nullable = false, length = 255)
    private String externalCourseId;

    @Column(name = "course_name", nullable = false, length = 255)
    private String courseName;

    @Column(name = "course_id")
    private UUID courseId;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected EcampusCourseMapping() {}

    EcampusCourseMapping(
            UUID id,
            UUID userId,
            String externalCourseId,
            String courseName,
            Instant now) {
        this.id = Objects.requireNonNull(id);
        this.userId = Objects.requireNonNull(userId);
        this.externalCourseId = requireText(externalCourseId);
        this.courseName = requireText(courseName);
        this.createdAt = Objects.requireNonNull(now);
        this.updatedAt = now;
    }

    boolean rename(String newCourseName, Instant now) {
        String normalized = requireText(newCourseName);
        if (courseName.equals(normalized)) {
            return false;
        }
        courseName = normalized;
        updatedAt = Objects.requireNonNull(now);
        return true;
    }

    boolean assignCourse(UUID newCourseId, Instant now) {
        if (Objects.equals(courseId, newCourseId)) {
            return false;
        }
        courseId = Objects.requireNonNull(newCourseId);
        updatedAt = Objects.requireNonNull(now);
        return true;
    }

    private static String requireText(String value) {
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException("value must not be blank");
        }
        return value.strip();
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public String getExternalCourseId() { return externalCourseId; }
    public String getCourseName() { return courseName; }
    public UUID getCourseId() { return courseId; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
