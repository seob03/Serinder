package com.serinder.ecampus;

import com.serinder.calendarimport.CalendarImportService;
import com.serinder.calendarimport.MissingEventPolicy;
import com.serinder.calendarimport.model.ImportResult;
import java.io.ByteArrayInputStream;
import java.util.UUID;
import org.springframework.stereotype.Service;

@Service
public class EcampusSyncService {
    private final EcampusAuthenticator authenticator;
    private final EcampusCalendarExportClient calendarExport;
    private final CalendarImportService imports;

    public EcampusSyncService(
            EcampusAuthenticator authenticator,
            EcampusCalendarExportClient calendarExport,
            CalendarImportService imports) {
        this.authenticator = authenticator;
        this.calendarExport = calendarExport;
        this.imports = imports;
    }

    public EcampusSyncResponse sync(
            UUID userId, String studentId, String password) {
        try (EcampusHttpSession session =
                authenticator.authenticate(studentId, password)) {
            byte[] calendar = calendarExport.download(session);
            ImportResult imported = imports.importCalendar(
                    userId,
                    "ecampus.ics",
                    new ByteArrayInputStream(calendar),
                    MissingEventPolicy.KEEP_MISSING);
            return new EcampusSyncResponse(imported.processed(), 0, false);
        }
    }
}
