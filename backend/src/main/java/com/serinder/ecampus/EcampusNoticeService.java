package com.serinder.ecampus;

import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;

import com.serinder.ecampus.rag.EcampusDocument;
import com.serinder.ecampus.rag.EcampusDocumentRepository;
import java.time.Instant;
import java.util.Comparator;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class EcampusNoticeService {
    private static final Comparator<EcampusDocument> NEWEST_FIRST = Comparator
            .comparing(
                    EcampusDocument::getPublishedAt,
                    Comparator.nullsLast(Comparator.reverseOrder()))
            .thenComparing(
                    EcampusDocument::getUpdatedAt,
                    Comparator.reverseOrder());

    private final EcampusDocumentRepository documents;

    public EcampusNoticeService(EcampusDocumentRepository documents) {
        this.documents = documents;
    }

    @Transactional(readOnly = true)
    public EcampusNoticeListResponse list(UUID userId) {
        List<EcampusDocument> stored = documents.findAllByUserIdAndSourceType(userId, NOTICE);
        List<EcampusNoticeResponse> notices = stored.stream()
                .sorted(NEWEST_FIRST)
                .map(this::response)
                .toList();
        Instant lastSyncedAt = stored.stream()
                .map(EcampusDocument::getLastSyncedAt)
                .max(Comparator.naturalOrder())
                .orElse(null);
        return new EcampusNoticeListResponse(notices, lastSyncedAt);
    }

    private EcampusNoticeResponse response(EcampusDocument document) {
        Instant publishedAt = document.getPublishedAt() == null
                ? document.getLastSyncedAt()
                : document.getPublishedAt();
        return new EcampusNoticeResponse(
                document.getExternalId(),
                valueOrEmpty(document.getExternalCourseId()),
                valueOrEmpty(document.getCourseName()),
                document.getTitle(),
                document.getBody(),
                document.getBodyHtml(),
                valueOrDefault(document.getAuthor(), "eCampus"),
                publishedAt,
                document.getSourceUrl());
    }

    private String valueOrEmpty(String value) {
        return valueOrDefault(value, "");
    }

    private String valueOrDefault(String value, String fallback) {
        return value == null || value.isBlank() ? fallback : value;
    }
}
