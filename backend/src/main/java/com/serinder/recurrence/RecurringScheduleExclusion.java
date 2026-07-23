package com.serinder.recurrence;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;
import java.io.Serializable;
import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "recurring_schedule_exclusions")
@IdClass(RecurringScheduleExclusion.Key.class)
public class RecurringScheduleExclusion {
    @Id @Column(name = "schedule_id") private UUID scheduleId;
    @Id @Column(name = "occurrence_number") private int occurrenceNumber;
    @Column(name = "user_id", nullable = false) private UUID userId;
    @Column(name = "created_at", nullable = false) private Instant createdAt;

    protected RecurringScheduleExclusion() {}

    public RecurringScheduleExclusion(UUID scheduleId, UUID userId, int occurrenceNumber, Instant createdAt) {
        this.scheduleId = scheduleId;
        this.userId = userId;
        this.occurrenceNumber = occurrenceNumber;
        this.createdAt = createdAt;
    }

    public int getOccurrenceNumber() { return occurrenceNumber; }

    public record Key(UUID scheduleId, int occurrenceNumber) implements Serializable {}
}
