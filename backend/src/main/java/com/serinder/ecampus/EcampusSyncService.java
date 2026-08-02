package com.serinder.ecampus;

import com.serinder.calendarimport.CalendarImportService;
import com.serinder.calendarimport.MissingEventPolicy;
import com.serinder.calendarimport.model.ImportResult;
import com.serinder.ecampus.rag.ContentCollectionResult;
import com.serinder.ecampus.rag.EcampusContentCollector;
import com.serinder.ecampus.rag.EcampusRagIndexer;
import com.serinder.ecampus.rag.IndexingResult;
import java.io.ByteArrayInputStream;
import java.util.Map;
import java.util.TreeMap;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

@Service
public class EcampusSyncService {
    private static final Logger log = LoggerFactory.getLogger(EcampusSyncService.class);

    private final EcampusAuthenticator authenticator;
    private final EcampusCalendarExportClient calendarExport;
    private final CalendarImportService imports;
    private final EcampusContentCollector contentCollector;
    private final EcampusRagIndexer ragIndexer;

    public EcampusSyncService(
            EcampusAuthenticator authenticator,
            EcampusCalendarExportClient calendarExport,
            CalendarImportService imports,
            EcampusContentCollector contentCollector,
            EcampusRagIndexer ragIndexer) {
        this.authenticator = authenticator;
        this.calendarExport = calendarExport;
        this.imports = imports;
        this.contentCollector = contentCollector;
        this.ragIndexer = ragIndexer;
    }

    public EcampusSyncResponse sync(
            UUID userId, String studentId, String password) {
        try (EcampusHttpSession session =
                authenticator.authenticate(studentId, password)) {
            BranchResult schedules = syncSchedules(userId, session);
            BranchResult documents = syncDocuments(userId, session);
            boolean partial = schedules.failed() || documents.failed();
            log.info(
                    "ecampus-sync stage=complete result={} schedules={} documents={}",
                    partial ? "partial" : "success",
                    schedules.count(),
                    documents.count());
            return new EcampusSyncResponse(
                    schedules.count(),
                    documents.count(),
                    partial);
        }
    }

    private BranchResult syncSchedules(
            UUID userId, EcampusHttpSession session) {
        try {
            byte[] calendar = calendarExport.download(session).content();
            ImportResult imported = imports.importCalendar(
                    userId,
                    "ecampus.ics",
                    new ByteArrayInputStream(calendar),
                    MissingEventPolicy.KEEP_MISSING);
            log.info(
                    "ecampus-sync stage=schedule-sync result=success processed={}",
                    imported.processed());
            return new BranchResult(imported.processed(), false);
        } catch (RuntimeException exception) {
            log.warn(
                    "ecampus-sync stage=schedule-sync result=failed failureType={}",
                    rootCauseType(exception));
            return new BranchResult(0, true);
        }
    }

    private BranchResult syncDocuments(
            UUID userId, EcampusHttpSession session) {
        try {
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
            boolean partial =
                    !collected.failures().isEmpty() || indexed.partial();
            return new BranchResult(indexed.documentCount(), partial);
        } catch (RuntimeException exception) {
            log.warn(
                    "ecampus-sync stage=document-sync result=failed failureType={}",
                    rootCauseType(exception));
            return new BranchResult(0, true);
        }
    }

    private Map<String, Long> summarizeFailures(ContentCollectionResult collected) {
        Map<String, Long> summary = new TreeMap<>();
        collected.failures().forEach(failure -> summary.merge(
                failure.sourceType() + ":" + failure.reasonCode(), 1L, Long::sum));
        return summary;
    }

    private String rootCauseType(Throwable throwable) {
        Throwable cause = throwable;
        while (cause.getCause() != null && cause.getCause() != cause) {
            cause = cause.getCause();
        }
        return cause.getClass().getSimpleName();
    }

    private record BranchResult(int count, boolean failed) {}
}
