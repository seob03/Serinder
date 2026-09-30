package com.serinder.ecampus;

import com.serinder.ecampus.rag.ContentCollectionResult;
import com.serinder.ecampus.rag.EcampusContentCollector;
import com.serinder.ecampus.rag.EcampusRagIndexer;
import com.serinder.ecampus.rag.IndexingResult;
import java.util.UUID;
import java.util.function.Consumer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

@Service
public class EcampusNoticeSyncService {
    private static final Logger log = LoggerFactory.getLogger(EcampusNoticeSyncService.class);

    private final EcampusAuthenticator authenticator;
    private final EcampusContentCollector contentCollector;
    private final EcampusRagIndexer ragIndexer;

    public EcampusNoticeSyncService(
            EcampusAuthenticator authenticator,
            EcampusContentCollector contentCollector,
            EcampusRagIndexer ragIndexer) {
        this.authenticator = authenticator;
        this.contentCollector = contentCollector;
        this.ragIndexer = ragIndexer;
    }

    public EcampusNoticeSyncResponse sync(
            UUID userId,
            String studentId,
            String password) {
        return sync(userId, studentId, password, ignored -> {});
    }

    public EcampusNoticeSyncResponse sync(
            UUID userId,
            String studentId,
            String password,
            Consumer<EcampusSyncStep> progress) {
        progress.accept(EcampusSyncStep.AUTHENTICATING);
        try (EcampusHttpSession session = authenticator.authenticate(studentId, password)) {
            progress.accept(EcampusSyncStep.COLLECTING_NOTICES);
            ContentCollectionResult collected = contentCollector.collectNotices(session);
            progress.accept(EcampusSyncStep.INDEXING_NOTICES);
            IndexingResult indexed = ragIndexer.index(userId, collected.documents());
            boolean partial = !collected.failures().isEmpty() || indexed.partial();
            log.atLevel(partial ? org.slf4j.event.Level.WARN : org.slf4j.event.Level.INFO)
                    .log(
                            "ecampus-notice-sync result={} discovered={} collectionFailed={} "
                                    + "indexed={} unchanged={} indexingFailed={}",
                            partial ? "partial" : "success",
                            collected.documents().size(),
                            collected.failures().size(),
                            indexed.indexedCount(),
                            indexed.unchangedCount(),
                            indexed.failedCount());
            return new EcampusNoticeSyncResponse(indexed.documentCount(), partial);
        }
    }
}
