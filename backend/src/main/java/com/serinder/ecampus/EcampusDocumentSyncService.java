package com.serinder.ecampus;

import com.serinder.ecampus.rag.ContentCollectionResult;
import com.serinder.ecampus.rag.EcampusContentCollector;
import com.serinder.ecampus.rag.EcampusRagIndexer;
import com.serinder.ecampus.rag.IndexingResult;
import java.util.Map;
import java.util.TreeMap;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

@Service
public class EcampusDocumentSyncService {
    private static final Logger log = LoggerFactory.getLogger(EcampusDocumentSyncService.class);

    private final EcampusAuthenticator authenticator;
    private final EcampusContentCollector contentCollector;
    private final EcampusRagIndexer ragIndexer;

    public EcampusDocumentSyncService(
            EcampusAuthenticator authenticator,
            EcampusContentCollector contentCollector,
            EcampusRagIndexer ragIndexer) {
        this.authenticator = authenticator;
        this.contentCollector = contentCollector;
        this.ragIndexer = ragIndexer;
    }

    public EcampusDocumentSyncResponse sync(UUID userId, String studentId, String password) {
        try (EcampusHttpSession session = authenticator.authenticate(studentId, password)) {
            ContentCollectionResult collected = contentCollector.collect(session);
            boolean collectionPartial = !collected.failures().isEmpty();
            log.atLevel(collectionPartial ? org.slf4j.event.Level.WARN : org.slf4j.event.Level.INFO)
                    .log(
                            "ecampus-sync stage=document-collection result={} "
                                    + "discovered={} failed={} failureSummary={}",
                            collectionPartial ? "partial" : "success",
                            collected.documents().size(),
                            collected.failures().size(),
                            summarizeFailures(collected));
            IndexingResult indexed = ragIndexer.index(userId, collected.documents());
            log.atLevel(indexed.partial() ? org.slf4j.event.Level.WARN : org.slf4j.event.Level.INFO)
                    .log(
                            "ecampus-sync stage=document-index result={} "
                                    + "indexed={} unchanged={} failed={}",
                            indexed.partial() ? "partial" : "success",
                            indexed.indexedCount(),
                            indexed.unchangedCount(),
                            indexed.failedCount());
            return new EcampusDocumentSyncResponse(
                    indexed.documentCount(), collectionPartial || indexed.partial());
        }
    }

    private Map<String, Long> summarizeFailures(ContentCollectionResult collected) {
        Map<String, Long> summary = new TreeMap<>();
        collected.failures().forEach(failure -> summary.merge(
                failure.sourceType() + ":" + failure.reasonCode(), 1L, Long::sum));
        return summary;
    }
}
