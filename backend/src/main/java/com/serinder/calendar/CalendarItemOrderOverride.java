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
@Table(name = "calendar_item_order_overrides", uniqueConstraints = @UniqueConstraint(
        columnNames = {"user_id", "calendar_date", "item_type", "item_id"}))
public class CalendarItemOrderOverride {
    public enum ItemType { IMPORTED_EVENT, PERSONAL_TODO }

    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "calendar_date", nullable = false)
    private LocalDate calendarDate;

    @Enumerated(EnumType.STRING)
    @Column(name = "item_type", nullable = false, length = 32)
    private ItemType itemType;

    @Column(name = "item_id", nullable = false)
    private UUID itemId;

    @Column(name = "display_order", nullable = false)
    private int displayOrder;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected CalendarItemOrderOverride() {}

    CalendarItemOrderOverride(
            UUID id,
            UUID userId,
            LocalDate calendarDate,
            ItemType itemType,
            UUID itemId,
            int displayOrder,
            Instant now) {
        this.id = id;
        this.userId = userId;
        this.calendarDate = calendarDate;
        this.itemType = itemType;
        this.itemId = itemId;
        this.displayOrder = displayOrder;
        this.createdAt = now;
        this.updatedAt = now;
    }

    void updateDisplayOrder(int displayOrder, Instant now) {
        this.displayOrder = displayOrder;
        this.updatedAt = now;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public LocalDate getCalendarDate() { return calendarDate; }
    public ItemType getItemType() { return itemType; }
    public UUID getItemId() { return itemId; }
    public int getDisplayOrder() { return displayOrder; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
