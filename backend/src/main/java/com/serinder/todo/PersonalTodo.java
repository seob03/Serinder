package com.serinder.todo;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "personal_todos")
public class PersonalTodo {
    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(nullable = false, length = 500)
    private String title;

    @Column(columnDefinition = "text")
    private String note;

    @Column(name = "due_at", nullable = false)
    private Instant dueAt;

    @Column(name = "ends_at")
    private Instant endsAt;

    @Column(name = "all_day", nullable = false)
    private boolean allDay;

    @Column(nullable = false)
    private boolean completed;

    @Column(nullable = false, length = 7)
    private String color;

    @Column(nullable = false)
    private boolean important;

    @Column(name = "folder_id")
    private UUID folderId;

    @Column(name = "display_order", nullable = false)
    private int displayOrder;

    @Column(name = "completed_at")
    private Instant completedAt;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected PersonalTodo() {}

    public PersonalTodo(
            UUID id,
            UUID userId,
            String title,
            String note,
            Instant dueAt,
            boolean allDay,
            boolean completed,
            Instant completedAt,
            Instant now) {
        this(id, userId, title, note, dueAt, null, allDay, completed, completedAt,
                TodoColorPalette.DEFAULT, false, null, 0, now);
    }

    public PersonalTodo(
            UUID id,
            UUID userId,
            String title,
            String note,
            Instant dueAt,
            Instant endsAt,
            boolean allDay,
            boolean completed,
            Instant completedAt,
            String color,
            boolean important,
            UUID folderId,
            int displayOrder,
            Instant now) {
        this.id = id;
        this.userId = userId;
        this.title = title;
        this.note = note;
        this.dueAt = dueAt;
        this.endsAt = endsAt;
        this.allDay = allDay;
        this.completed = completed;
        this.completedAt = completedAt;
        this.color = color;
        this.important = important;
        this.folderId = folderId;
        this.displayOrder = displayOrder;
        this.createdAt = now;
        this.updatedAt = now;
    }

    public void update(
            String title,
            String note,
            boolean updateNote,
            Instant dueAt,
            Instant endsAt,
            boolean updateEndsAt,
            Boolean allDay,
            Boolean completed,
            String color,
            Boolean important,
            UUID folderId,
            boolean updateFolder,
            Integer displayOrder,
            Instant now) {
        if (title != null) this.title = title;
        if (updateNote) this.note = note;
        if (dueAt != null) this.dueAt = dueAt;
        if (updateEndsAt) this.endsAt = endsAt;
        if (allDay != null) this.allDay = allDay;
        if (completed != null) {
            if (completed && !this.completed) this.completedAt = now;
            if (!completed) this.completedAt = null;
            this.completed = completed;
        }
        if (color != null) this.color = color;
        if (important != null) this.important = important;
        if (updateFolder) this.folderId = folderId;
        if (displayOrder != null) this.displayOrder = displayOrder;
        this.updatedAt = now;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public String getTitle() { return title; }
    public String getNote() { return note; }
    public Instant getDueAt() { return dueAt; }
    public Instant getEndsAt() { return endsAt; }
    public boolean isAllDay() { return allDay; }
    public boolean isCompleted() { return completed; }
    public Instant getCompletedAt() { return completedAt; }
    public String getColor() { return color; }
    public boolean isImportant() { return important; }
    public UUID getFolderId() { return folderId; }
    public int getDisplayOrder() { return displayOrder; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
