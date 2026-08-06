package com.serinder.todo;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "todo_color_palettes")
class TodoColor {
    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(nullable = false, length = 7)
    private String color;

    @Column(nullable = false, length = 100)
    private String label;

    @Column(name = "display_order", nullable = false)
    private int displayOrder;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected TodoColor() {}

    TodoColor(UUID id, UUID userId, String color, String label, int displayOrder, Instant now) {
        this.id = id;
        this.userId = userId;
        this.color = color;
        this.label = label;
        this.displayOrder = displayOrder;
        this.createdAt = now;
        this.updatedAt = now;
    }

    void update(String label, String color, Instant now) {
        this.label = label;
        this.color = color;
        this.updatedAt = now;
    }

    UUID getId() { return id; }
    UUID getUserId() { return userId; }
    String getColor() { return color; }
    String getLabel() { return label; }
    int getDisplayOrder() { return displayOrder; }
    Instant getCreatedAt() { return createdAt; }
    Instant getUpdatedAt() { return updatedAt; }
}
