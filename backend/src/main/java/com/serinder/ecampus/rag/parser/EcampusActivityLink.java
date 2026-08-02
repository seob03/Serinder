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
        URI sourceUrl,
        URI referrerUrl) {

    public EcampusActivityLink {
        Objects.requireNonNull(sourceType, "sourceType must not be null");
        requireText(externalId, "externalId");
        requireText(title, "title");
        Objects.requireNonNull(sourceUrl, "sourceUrl must not be null");
        Objects.requireNonNull(referrerUrl, "referrerUrl must not be null");
    }

    public EcampusActivityLink(
            EcampusSourceType sourceType,
            String externalId,
            String externalCourseId,
            String courseName,
            String title,
            URI sourceUrl) {
        this(
                sourceType,
                externalId,
                externalCourseId,
                courseName,
                title,
                sourceUrl,
                sourceUrl);
    }

    private static void requireText(String value, String field) {
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException(field + " must not be blank");
        }
    }
}
