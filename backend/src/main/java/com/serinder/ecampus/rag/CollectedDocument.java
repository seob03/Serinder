package com.serinder.ecampus.rag;

import java.net.URI;
import java.time.Instant;
import java.util.Objects;

public record CollectedDocument(
        EcampusSourceType sourceType,
        String externalId,
        String externalCourseId,
        String courseName,
        String title,
        String body,
        String bodyHtml,
        URI sourceUrl,
        String author,
        Instant publishedAt) {

    public CollectedDocument {
        Objects.requireNonNull(sourceType, "sourceType must not be null");
        requireText(externalId, "externalId");
        requireText(title, "title");
        requireText(body, "body");
        validateSourceUrl(sourceUrl);
    }

    public CollectedDocument(
            EcampusSourceType sourceType,
            String externalId,
            String externalCourseId,
            String courseName,
            String title,
            String body,
            URI sourceUrl) {
        this(
                sourceType,
                externalId,
                externalCourseId,
                courseName,
                title,
                body,
                null,
                sourceUrl,
                null,
                null);
    }

    public CollectedDocument(
            EcampusSourceType sourceType,
            String externalId,
            String externalCourseId,
            String courseName,
            String title,
            String body,
            String bodyHtml,
            URI sourceUrl) {
        this(
                sourceType,
                externalId,
                externalCourseId,
                courseName,
                title,
                body,
                bodyHtml,
                sourceUrl,
                null,
                null);
    }

    public CollectedDocument(
            EcampusSourceType sourceType,
            String externalId,
            String externalCourseId,
            String courseName,
            String title,
            String body,
            URI sourceUrl,
            String author,
            Instant publishedAt) {
        this(
                sourceType,
                externalId,
                externalCourseId,
                courseName,
                title,
                body,
                null,
                sourceUrl,
                author,
                publishedAt);
    }

    private static void requireText(String value, String field) {
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException(field + " must not be blank");
        }
    }

    private static void validateSourceUrl(URI sourceUrl) {
        if (sourceUrl == null
                || !sourceUrl.isAbsolute()
                || sourceUrl.getHost() == null
                || (!"http".equalsIgnoreCase(sourceUrl.getScheme())
                && !"https".equalsIgnoreCase(sourceUrl.getScheme()))) {
            throw new IllegalArgumentException("sourceUrl must be an absolute HTTP(S) URL");
        }
    }
}
