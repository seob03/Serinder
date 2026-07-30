package com.serinder.ecampus.rag;

import java.net.URI;
import java.util.Objects;

public record CollectedDocument(
        EcampusSourceType sourceType,
        String externalId,
        String externalCourseId,
        String courseName,
        String title,
        String body,
        URI sourceUrl) {

    public CollectedDocument {
        Objects.requireNonNull(sourceType, "sourceType must not be null");
        requireText(externalId, "externalId");
        requireText(title, "title");
        requireText(body, "body");
        validateSourceUrl(sourceUrl);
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
