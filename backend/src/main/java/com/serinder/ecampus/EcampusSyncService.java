package com.serinder.ecampus;

import com.serinder.calendarimport.CalendarImportService;
import com.serinder.calendarimport.MissingEventPolicy;
import com.serinder.calendarimport.model.ImportResult;
import com.serinder.ecampus.rag.ContentCollectionResult;
import com.serinder.ecampus.rag.EcampusContentCollector;
import com.serinder.ecampus.rag.EcampusRagIndexer;
import com.serinder.ecampus.rag.IndexingResult;
import java.io.ByteArrayInputStream;
import java.util.UUID;
import org.springframework.stereotype.Service;

@Service
public class EcampusSyncService {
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
            return new EcampusSyncResponse(
                    schedules.count(),
                    documents.count(),
                    schedules.failed() || documents.failed());
        }
    }

    private BranchResult syncSchedules(
            UUID userId, EcampusHttpSession session) {
        try {
            byte[] calendar = calendarExport.download(session);
            ImportResult imported = imports.importCalendar(
                    userId,
                    "ecampus.ics",
                    new ByteArrayInputStream(calendar),
                    MissingEventPolicy.KEEP_MISSING);
            return new BranchResult(imported.processed(), false);
        } catch (RuntimeException exception) {
            return new BranchResult(0, true);
        }
    }

    private BranchResult syncDocuments(
            UUID userId, EcampusHttpSession session) {
        try {
            ContentCollectionResult collected = contentCollector.collect(session);
            IndexingResult indexed = ragIndexer.index(userId, collected.documents());
            boolean partial =
                    !collected.failures().isEmpty() || indexed.partial();
            return new BranchResult(indexed.documentCount(), partial);
        } catch (RuntimeException exception) {
            return new BranchResult(0, true);
        }
    }

    private record BranchResult(int count, boolean failed) {}
}
