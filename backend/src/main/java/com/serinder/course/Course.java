package com.serinder.course;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "courses", uniqueConstraints =
        @UniqueConstraint(columnNames = {"user_id", "normalized_name"}))
public class Course {
    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(nullable = false)
    private String name;

    @Column(name = "normalized_name", nullable = false)
    private String normalizedName;

    @Column(nullable = false, length = 7)
    private String color;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected Course() {}

    public Course(UUID id, UUID userId, String name, String normalizedName, String color, Instant now) {
        this.id = id;
        this.userId = userId;
        this.name = name;
        this.normalizedName = normalizedName;
        this.color = color;
        this.createdAt = now;
        this.updatedAt = now;
    }

    public void updateColor(String color, Instant now) {
        this.color = color;
        this.updatedAt = now;
    }

    public boolean rename(String name, String normalizedName, Instant now) {
        if (this.name.equals(name) && this.normalizedName.equals(normalizedName)) {
            return false;
        }
        this.name = name;
        this.normalizedName = normalizedName;
        this.updatedAt = now;
        return true;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public String getName() { return name; }
    public String getNormalizedName() { return normalizedName; }
    public String getColor() { return color; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
