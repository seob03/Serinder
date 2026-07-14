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

    @Column(name = "all_day", nullable = false)
    private boolean allDay;

    @Column(nullable = false)
    private boolean completed;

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
        this.id = id;
        this.userId = userId;
        this.title = title;
        this.note = note;
        this.dueAt = dueAt;
        this.allDay = allDay;
        this.completed = completed;
        this.completedAt = completedAt;
        this.createdAt = now;
        this.updatedAt = now;
    }

    public void update(
            String title,
            String note,
            boolean updateNote,
            Instant dueAt,
            Boolean allDay,
            Boolean completed,
            Instant now) {
        if (title != null) this.title = title;
        if (updateNote) this.note = note;
        if (dueAt != null) this.dueAt = dueAt;
        if (allDay != null) this.allDay = allDay;
        if (completed != null) {
            if (completed && !this.completed) this.completedAt = now;
            if (!completed) this.completedAt = null;
            this.completed = completed;
        }
        this.updatedAt = now;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public String getTitle() { return title; }
    public String getNote() { return note; }
    public Instant getDueAt() { return dueAt; }
    public boolean isAllDay() { return allDay; }
    public boolean isCompleted() { return completed; }
    public Instant getCompletedAt() { return completedAt; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
