package com.serinder.calendar;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import java.time.Instant;
import java.time.LocalDate;
import java.util.UUID;

@Entity
@Table(name = "calendar_item_placements", uniqueConstraints =
        @UniqueConstraint(columnNames = {"user_id", "item_type", "item_id"}))
public class CalendarItemPlacement {
    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Enumerated(EnumType.STRING)
    @Column(name = "item_type", nullable = false, length = 32)
    private CalendarItemOrderOverride.ItemType itemType;

    @Column(name = "item_id", nullable = false)
    private UUID itemId;

    @Column(name = "scheduled_date")
    private LocalDate scheduledDate;

    @Column(name = "planned_start_at")
    private Instant plannedStartAt;

    @Column(name = "planned_end_at")
    private Instant plannedEndAt;

    @Column(name = "folder_id")
    private UUID folderId;

    @Column(name = "display_order", nullable = false)
    private int displayOrder;

    @Column(name = "user_modified", nullable = false)
    private boolean userModified;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected CalendarItemPlacement() {}

    CalendarItemPlacement(
            UUID id,
            UUID userId,
            CalendarItemOrderOverride.ItemType itemType,
            UUID itemId,
            Instant now) {
        this.id = id;
        this.userId = userId;
        this.itemType = itemType;
        this.itemId = itemId;
        this.displayOrder = 0;
        this.userModified = false;
        this.createdAt = now;
        this.updatedAt = now;
    }

    void move(LocalDate scheduledDate, UUID folderId, int displayOrder, Instant now) {
        if (scheduledDate == null) {
            plannedStartAt = null;
            plannedEndAt = null;
        } else if (plannedStartAt != null && this.scheduledDate != null
                && !scheduledDate.equals(this.scheduledDate)) {
            long days = java.time.temporal.ChronoUnit.DAYS.between(this.scheduledDate, scheduledDate);
            plannedStartAt = plannedStartAt.plus(days, java.time.temporal.ChronoUnit.DAYS);
            plannedEndAt = plannedEndAt.plus(days, java.time.temporal.ChronoUnit.DAYS);
        }
        this.scheduledDate = scheduledDate;
        this.folderId = folderId;
        this.displayOrder = displayOrder;
        this.userModified = true;
        this.updatedAt = now;
    }

    void schedule(Instant plannedStartAt, Instant plannedEndAt, LocalDate scheduledDate, Instant now) {
        this.plannedStartAt = plannedStartAt;
        this.plannedEndAt = plannedEndAt;
        if (plannedStartAt != null) {
            this.scheduledDate = scheduledDate;
            this.folderId = null;
        }
        this.userModified = true;
        this.updatedAt = now;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public CalendarItemOrderOverride.ItemType getItemType() { return itemType; }
    public UUID getItemId() { return itemId; }
    public LocalDate getScheduledDate() { return scheduledDate; }
    public Instant getPlannedStartAt() { return plannedStartAt; }
    public Instant getPlannedEndAt() { return plannedEndAt; }
    public UUID getFolderId() { return folderId; }
    public int getDisplayOrder() { return displayOrder; }
    public boolean isUserModified() { return userModified; }
}
