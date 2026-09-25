package com.serinder.event;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import java.time.Instant;
import java.util.UUID;
import java.util.Objects;

@Entity
@Table(name = "imported_events", uniqueConstraints =
        @UniqueConstraint(columnNames = {"user_id", "source_uid"}))
public class ImportedEvent {
    public enum SourceStatus { ACTIVE, ARCHIVED }

    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "course_id", nullable = false)
    private UUID courseId;

    @Column(name = "source_uid", nullable = false, length = 512)
    private String sourceUid;

    @Column(nullable = false, length = 500)
    private String summary;

    @Column(columnDefinition = "text")
    private String description;

    @Column(name = "display_title", length = 500)
    private String displayTitle;

    @Column(name = "title_evidence", columnDefinition = "text")
    private String titleEvidence;

    @Column(name = "title_enrichment_attempted", nullable = false)
    private boolean titleEnrichmentAttempted;

    @Column(name = "starts_at", nullable = false)
    private Instant startsAt;

    @Column(name = "ends_at")
    private Instant endsAt;

    @Column(name = "all_day", nullable = false)
    private boolean allDay;

    @Column(name = "source_last_modified")
    private Instant sourceLastModified;

    @Enumerated(EnumType.STRING)
    @Column(name = "source_status", nullable = false, length = 16)
    private SourceStatus sourceStatus;

    @Column(name = "last_seen_import_id")
    private UUID lastSeenImportId;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected ImportedEvent() {}

    public ImportedEvent(
            UUID id,
            UUID userId,
            UUID courseId,
            String sourceUid,
            String summary,
            String description,
            Instant startsAt,
            Instant endsAt,
            boolean allDay,
            Instant sourceLastModified,
            SourceStatus sourceStatus,
            UUID lastSeenImportId,
            Instant now) {
        this.id = id;
        this.userId = userId;
        this.courseId = courseId;
        this.sourceUid = sourceUid;
        this.summary = summary;
        this.description = description;
        this.startsAt = startsAt;
        this.endsAt = endsAt;
        this.allDay = allDay;
        this.sourceLastModified = sourceLastModified;
        this.sourceStatus = sourceStatus;
        this.lastSeenImportId = lastSeenImportId;
        this.createdAt = now;
        this.updatedAt = now;
    }

    public boolean applySource(
            UUID courseId,
            String summary,
            String description,
            Instant startsAt,
            Instant endsAt,
            boolean allDay,
            Instant sourceLastModified,
            UUID importId,
            Instant now) {
        boolean titleInputChanged = !Objects.equals(this.summary, summary)
                || !Objects.equals(this.description, description)
                || !Objects.equals(this.sourceLastModified, sourceLastModified);
        boolean changed = !Objects.equals(this.courseId, courseId)
                || !Objects.equals(this.summary, summary)
                || !Objects.equals(this.description, description)
                || !Objects.equals(this.startsAt, startsAt)
                || !Objects.equals(this.endsAt, endsAt)
                || this.allDay != allDay
                || !Objects.equals(this.sourceLastModified, sourceLastModified);
        this.courseId = courseId;
        this.summary = summary;
        this.description = description;
        this.startsAt = startsAt;
        this.endsAt = endsAt;
        this.allDay = allDay;
        this.sourceLastModified = sourceLastModified;
        this.sourceStatus = SourceStatus.ACTIVE;
        this.lastSeenImportId = importId;
        this.updatedAt = now;
        if (titleInputChanged) {
            this.displayTitle = null;
            this.titleEvidence = null;
            this.titleEnrichmentAttempted = false;
        }
        return changed;
    }

    public boolean applyTitleEnrichment(String displayTitle, String titleEvidence, Instant now) {
        boolean changed = !this.titleEnrichmentAttempted
                || !Objects.equals(this.displayTitle, displayTitle)
                || !Objects.equals(this.titleEvidence, titleEvidence);
        this.displayTitle = displayTitle;
        this.titleEvidence = titleEvidence;
        this.titleEnrichmentAttempted = true;
        this.updatedAt = now;
        return changed;
    }

    public void archive(Instant now) {
        this.sourceStatus = SourceStatus.ARCHIVED;
        this.updatedAt = now;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public UUID getCourseId() { return courseId; }
    public String getSourceUid() { return sourceUid; }
    public String getSummary() { return summary; }
    public String getDescription() { return description; }
    public String getDisplayTitle() { return displayTitle; }
    public String getTitleEvidence() { return titleEvidence; }
    public boolean isTitleEnrichmentAttempted() { return titleEnrichmentAttempted; }
    public String getEffectiveTitle() {
        return displayTitle == null || displayTitle.isBlank() ? summary : displayTitle;
    }
    public Instant getStartsAt() { return startsAt; }
    public Instant getEndsAt() { return endsAt; }
    public boolean isAllDay() { return allDay; }
    public Instant getSourceLastModified() { return sourceLastModified; }
    public SourceStatus getSourceStatus() { return sourceStatus; }
    public UUID getLastSeenImportId() { return lastSeenImportId; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
