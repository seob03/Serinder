package com.serinder.calendarimport;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "import_histories")
public class ImportHistory {
    public enum Status { PROCESSING, SUCCEEDED, FAILED }

    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "original_filename", nullable = false)
    private String originalFilename;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 16)
    private Status status;

    @Column(name = "created_count", nullable = false)
    private int createdCount;

    @Column(name = "updated_count", nullable = false)
    private int updatedCount;

    @Column(name = "archived_count", nullable = false)
    private int archivedCount;

    @Column(name = "skipped_count", nullable = false)
    private int skippedCount;

    @Column(name = "error_summary", length = 500)
    private String errorSummary;

    @Column(name = "imported_at", nullable = false)
    private Instant importedAt;

    protected ImportHistory() {}

    public ImportHistory(UUID id, UUID userId, String originalFilename, Status status, Instant importedAt) {
        this.id = id;
        this.userId = userId;
        this.originalFilename = originalFilename;
        this.status = status;
        this.importedAt = importedAt;
    }

    public void succeed(int created, int updated, int archived, int skipped) {
        this.status = Status.SUCCEEDED;
        this.createdCount = created;
        this.updatedCount = updated;
        this.archivedCount = archived;
        this.skippedCount = skipped;
        this.errorSummary = null;
    }

    public void fail(String errorCode) {
        this.status = Status.FAILED;
        this.errorSummary = errorCode;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public String getOriginalFilename() { return originalFilename; }
    public Status getStatus() { return status; }
    public int getCreatedCount() { return createdCount; }
    public int getUpdatedCount() { return updatedCount; }
    public int getArchivedCount() { return archivedCount; }
    public int getSkippedCount() { return skippedCount; }
    public String getErrorSummary() { return errorSummary; }
    public Instant getImportedAt() { return importedAt; }
}
