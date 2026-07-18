package com.serinder.todo;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "todo_folders")
public class TodoFolder {
    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(nullable = false, length = 200)
    private String name;

    @Column(nullable = false)
    private boolean collapsed;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected TodoFolder() {}

    public TodoFolder(UUID id, UUID userId, String name, Instant now) {
        this.id = id;
        this.userId = userId;
        this.name = name;
        this.createdAt = now;
        this.updatedAt = now;
    }

    public void update(String name, Boolean collapsed, Instant now) {
        if (name != null) this.name = name;
        if (collapsed != null) this.collapsed = collapsed;
        this.updatedAt = now;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public String getName() { return name; }
    public boolean isCollapsed() { return collapsed; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
