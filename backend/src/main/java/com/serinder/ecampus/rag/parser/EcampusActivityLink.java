package com.serinder.ecampus.rag.parser;

import com.serinder.ecampus.rag.EcampusSourceType;
import java.net.URI;
import java.util.Objects;

public record EcampusActivityLink(
        EcampusSourceType sourceType,
        String externalId,
        String externalCourseId,
        String courseName,
        String title,
        URI sourceUrl) {

    public EcampusActivityLink {
        Objects.requireNonNull(sourceType, "sourceType must not be null");
        requireText(externalId, "externalId");
        requireText(title, "title");
        Objects.requireNonNull(sourceUrl, "sourceUrl must not be null");
    }

    private static void requireText(String value, String field) {
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException(field + " must not be blank");
        }
    }
}
