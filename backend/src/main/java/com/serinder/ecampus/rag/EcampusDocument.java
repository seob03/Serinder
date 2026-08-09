package com.serinder.ecampus.rag;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.Objects;
import java.util.UUID;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "ecampus_documents")
public class EcampusDocument {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "external_course_id", length = 255)
    private String externalCourseId;

    @Column(name = "course_name", length = 255)
    private String courseName;

    @Enumerated(EnumType.STRING)
    @Column(name = "source_type", nullable = false, length = 32)
    private EcampusSourceType sourceType;

    @Column(name = "external_id", nullable = false, length = 512)
    private String externalId;

    @Column(nullable = false, length = 500)
    private String title;

    @Column(nullable = false, columnDefinition = "text")
    private String body;

    @Column(name = "body_html", columnDefinition = "text")
    private String bodyHtml;

    @Column(length = 255)
    private String author;

    @Column(name = "published_at")
    private Instant publishedAt;

    @Column(name = "source_url", nullable = false, columnDefinition = "text")
    private String sourceUrl;

    @Column(name = "content_hash", nullable = false, columnDefinition = "char(64)")
    @JdbcTypeCode(SqlTypes.CHAR)
    private String contentHash;

    @Column(name = "last_synced_at", nullable = false)
    private Instant lastSyncedAt;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected EcampusDocument() {}

    public EcampusDocument(
            UUID userId,
            CollectedDocument document,
            String contentHash,
            Instant now) {
        this.userId = Objects.requireNonNull(userId, "userId must not be null");
        requireHash(contentHash);
        Objects.requireNonNull(now, "now must not be null");
        copyContent(document);
        this.contentHash = contentHash;
        this.lastSyncedAt = now;
        this.createdAt = now;
        this.updatedAt = now;
    }

    public boolean observe(
            CollectedDocument document,
            String newContentHash,
            Instant observedAt) {
        requireSameSource(document);
        requireHash(newContentHash);
        Objects.requireNonNull(observedAt, "observedAt must not be null");
        this.lastSyncedAt = observedAt;
        if (contentHash.equals(newContentHash)) {
            return false;
        }
        copyContent(document);
        this.contentHash = newContentHash;
        this.updatedAt = observedAt;
        return true;
    }

    private void requireSameSource(CollectedDocument document) {
        Objects.requireNonNull(document, "document must not be null");
        if (sourceType != document.sourceType()
                || !externalId.equals(document.externalId())) {
            throw new IllegalArgumentException("observed document must have the same source identity");
        }
    }

    private void copyContent(CollectedDocument document) {
        Objects.requireNonNull(document, "document must not be null");
        this.externalCourseId = document.externalCourseId();
        this.courseName = document.courseName();
        this.sourceType = document.sourceType();
        this.externalId = document.externalId();
        this.title = document.title();
        this.body = document.body();
        this.bodyHtml = document.bodyHtml();
        this.author = document.author();
        this.publishedAt = document.publishedAt();
        this.sourceUrl = document.sourceUrl().toString();
    }

    private static void requireHash(String contentHash) {
        if (contentHash == null || !contentHash.matches("[0-9a-f]{64}")) {
            throw new IllegalArgumentException(
                    "contentHash must be a lowercase SHA-256 hex value");
        }
    }

    public Long getId() { return id; }
    public UUID getUserId() { return userId; }
    public String getExternalCourseId() { return externalCourseId; }
    public String getCourseName() { return courseName; }
    public EcampusSourceType getSourceType() { return sourceType; }
    public String getExternalId() { return externalId; }
    public String getTitle() { return title; }
    public String getBody() { return body; }
    public String getBodyHtml() { return bodyHtml; }
    public String getAuthor() { return author; }
    public Instant getPublishedAt() { return publishedAt; }
    public String getSourceUrl() { return sourceUrl; }
    public String getContentHash() { return contentHash; }
    public Instant getLastSyncedAt() { return lastSyncedAt; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
