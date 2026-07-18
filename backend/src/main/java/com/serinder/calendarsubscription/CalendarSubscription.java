package com.serinder.calendarsubscription;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "calendar_subscriptions")
public class CalendarSubscription {
    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false, unique = true)
    private UUID userId;

    @Column(name = "encrypted_url", nullable = false, columnDefinition = "bytea")
    private byte[] encryptedUrl;

    @Column(name = "encryption_iv", nullable = false, columnDefinition = "bytea")
    private byte[] encryptionIv;

    @Column(nullable = false)
    private boolean active;

    @Column(name = "last_refreshed_at")
    private Instant lastRefreshedAt;

    @Column(name = "last_error", length = 100)
    private String lastError;

    @Column(name = "last_error_at")
    private Instant lastErrorAt;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected CalendarSubscription() {}

    CalendarSubscription(
            UUID id, UUID userId, byte[] encryptedUrl, byte[] encryptionIv, Instant now) {
        this.id = id;
        this.userId = userId;
        this.encryptedUrl = encryptedUrl.clone();
        this.encryptionIv = encryptionIv.clone();
        this.active = true;
        this.createdAt = now;
        this.updatedAt = now;
    }

    void replaceUrl(byte[] encryptedUrl, byte[] encryptionIv, Instant now) {
        this.encryptedUrl = encryptedUrl.clone();
        this.encryptionIv = encryptionIv.clone();
        this.active = true;
        this.lastRefreshedAt = null;
        this.lastError = null;
        this.lastErrorAt = null;
        this.updatedAt = now;
    }

    void refreshed(Instant now) {
        this.lastRefreshedAt = now;
        this.lastError = null;
        this.lastErrorAt = null;
        this.updatedAt = now;
    }

    void failed(String error, Instant now) {
        this.lastError = error.length() > 100 ? error.substring(0, 100) : error;
        this.lastErrorAt = now;
        this.updatedAt = now;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public byte[] getEncryptedUrl() { return encryptedUrl.clone(); }
    public byte[] getEncryptionIv() { return encryptionIv.clone(); }
    public boolean isActive() { return active; }
    public Instant getLastRefreshedAt() { return lastRefreshedAt; }
    public String getLastError() { return lastError; }
    public Instant getLastErrorAt() { return lastErrorAt; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
