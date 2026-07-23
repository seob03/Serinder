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

    @Column(length = 200)
    private String subject;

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

    @Column(name = "recurring_group_id")
    private UUID recurringGroupId;

    @Column(name = "recurring_schedule_id")
    private UUID recurringScheduleId;

    @Column(name = "occurrence_number")
    private Integer occurrenceNumber;

    @Column(nullable = false)
    private boolean detached;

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
        this(id, userId, title, null, note, dueAt, endsAt, allDay, completed, completedAt,
                color, important, folderId, displayOrder, now);
    }

    public PersonalTodo(
            UUID id,
            UUID userId,
            String title,
            String subject,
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
        this.subject = subject;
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
        this.detached = false;
        this.createdAt = now;
        this.updatedAt = now;
    }

    public void attachToRecurring(UUID scheduleId, int occurrenceNumber, Instant now) {
        this.recurringGroupId = scheduleId;
        this.recurringScheduleId = scheduleId;
        this.occurrenceNumber = occurrenceNumber;
        this.detached = false;
        this.updatedAt = now;
    }

    public void detachFromRecurring(Instant now) {
        this.recurringGroupId = null;
        this.recurringScheduleId = null;
        this.occurrenceNumber = null;
        this.detached = true;
        this.updatedAt = now;
    }

    public void markDetached(Instant now) {
        if (recurringScheduleId != null) {
            this.detached = true;
            this.updatedAt = now;
        }
    }

    public void update(
            String title,
            String subject,
            boolean updateSubject,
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
            Instant now) {
        if (title != null) this.title = title;
        if (updateSubject) this.subject = subject;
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
        this.updatedAt = now;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public String getTitle() { return title; }
    public String getSubject() { return subject; }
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
    public UUID getRecurringScheduleId() { return recurringScheduleId; }
    public Integer getOccurrenceNumber() { return occurrenceNumber; }
    public boolean isDetached() { return detached; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
