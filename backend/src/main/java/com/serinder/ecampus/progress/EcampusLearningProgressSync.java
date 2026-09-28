package com.serinder.ecampus.progress;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.Objects;
import java.util.UUID;

@Entity
@Table(name = "ecampus_learning_progress_syncs")
class EcampusLearningProgressSync {
    @Id
    @Column(name = "user_id")
    private UUID userId;

    @Column(name = "last_synced_at", nullable = false)
    private Instant lastSyncedAt;

    protected EcampusLearningProgressSync() {}

    EcampusLearningProgressSync(UUID userId, Instant lastSyncedAt) {
        this.userId = Objects.requireNonNull(userId);
        this.lastSyncedAt = Objects.requireNonNull(lastSyncedAt);
    }

    UUID getUserId() { return userId; }
    Instant getLastSyncedAt() { return lastSyncedAt; }
}
