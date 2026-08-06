package com.serinder.event;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "event_states", uniqueConstraints =
        @UniqueConstraint(columnNames = {"user_id", "event_id"}))
public class EventState {
    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "event_id", nullable = false)
    private UUID eventId;

    @Column(nullable = false)
    private boolean completed;

    @Column(name = "completed_at")
    private Instant completedAt;

    @Column(nullable = false)
    private boolean important;

    @Column(name = "display_order", nullable = false)
    private int displayOrder;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected EventState() {}

    public EventState(
            UUID id,
            UUID userId,
            UUID eventId,
            boolean completed,
            Instant completedAt,
            Instant now) {
        this.id = id;
        this.userId = userId;
        this.eventId = eventId;
        this.completed = completed;
        this.completedAt = completedAt;
        this.important = false;
        this.displayOrder = 0;
        this.createdAt = now;
        this.updatedAt = now;
    }

    public void update(Boolean completed, Boolean important, Instant now) {
        if (completed != null) {
            if (completed && !this.completed) {
                this.completedAt = now;
            } else if (!completed) {
                this.completedAt = null;
            }
            this.completed = completed;
        }
        if (important != null) this.important = important;
        this.updatedAt = now;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public UUID getEventId() { return eventId; }
    public boolean isCompleted() { return completed; }
    public Instant getCompletedAt() { return completedAt; }
    public boolean isImportant() { return important; }
    public int getDisplayOrder() { return displayOrder; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
