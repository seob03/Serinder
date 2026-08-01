package com.serinder.ecampus.rag;

import java.util.List;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

@Service
public class EcampusRagIndexer {
    private static final Logger log = LoggerFactory.getLogger(EcampusRagIndexer.class);
    private static final int MAX_LOG_TEXT_LENGTH = 160;

    private final EcampusDocumentIndexTransaction transactions;

    public EcampusRagIndexer(EcampusDocumentIndexTransaction transactions) {
        this.transactions = transactions;
    }

    public IndexingResult index(
            UUID userId, List<CollectedDocument> collectedDocuments) {
        int indexed = 0;
        int unchanged = 0;
        int failed = 0;
        for (CollectedDocument document : collectedDocuments) {
            try {
                EcampusDocumentIndexTransaction.IndexOneResult result =
                        transactions.indexOne(userId, document);
                if (result == EcampusDocumentIndexTransaction.IndexOneResult.INDEXED) {
                    indexed++;
                    logIndexedDocument("indexed", document);
                } else {
                    unchanged++;
                    logIndexedDocument("unchanged", document);
                }
            } catch (RuntimeException exception) {
                failed++;
                log.warn(
                        "ecampus-rag stage=document-index-item result=failed "
                                + "sourceType={} externalId={} courseName=\"{}\" "
                                + "title=\"{}\" failureType={}",
                        document.sourceType(),
                        safeLogText(document.externalId()),
                        safeLogText(document.courseName()),
                        safeLogText(document.title()),
                        rootCauseType(exception));
            }
        }
        boolean partial = failed > 0;
        log.atLevel(partial ? org.slf4j.event.Level.WARN : org.slf4j.event.Level.INFO)
                .log(
                        "ecampus-rag stage=document-index-summary result={} "
                                + "indexed={} unchanged={} failed={}",
                        partial ? "partial" : "success",
                        indexed,
                        unchanged,
                        failed);
        return new IndexingResult(indexed, unchanged, failed);
    }

    private void logIndexedDocument(String result, CollectedDocument document) {
        log.info(
                "ecampus-rag stage=document-index-item result={} "
                        + "sourceType={} externalId={} courseName=\"{}\" title=\"{}\"",
                result,
                document.sourceType(),
                safeLogText(document.externalId()),
                safeLogText(document.courseName()),
                safeLogText(document.title()));
    }

    private String safeLogText(String value) {
        if (value == null) {
            return "";
        }
        String normalized = value
                .replaceAll("[\\p{Cntrl}]+", " ")
                .replaceAll("\\s+", " ")
                .replace('"', '\'')
                .trim();
        if (normalized.length() <= MAX_LOG_TEXT_LENGTH) {
            return normalized;
        }
        return normalized.substring(0, MAX_LOG_TEXT_LENGTH - 3) + "...";
    }

    private String rootCauseType(Throwable throwable) {
        Throwable cause = throwable;
        while (cause.getCause() != null && cause.getCause() != cause) {
            cause = cause.getCause();
        }
        return cause.getClass().getSimpleName();
    }
}
