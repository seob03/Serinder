package com.serinder.ecampus;

import static com.serinder.calendarimport.MissingEventPolicy.KEEP_MISSING;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.serinder.calendarimport.CalendarImportService;
import com.serinder.calendarimport.model.ImportResult;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

@ExtendWith(MockitoExtension.class)
class EcampusSyncServiceTest {
    @Mock EcampusAuthenticator authenticator;
    @Mock EcampusCalendarExportClient calendarExport;
    @Mock CalendarImportService imports;
    @Mock EcampusHttpSession session;

    private EcampusSyncService service;
    private UUID userId;

    @BeforeEach
    void setUp() {
        service = new EcampusSyncService(authenticator, calendarExport, imports);
        userId = UUID.randomUUID();
    }

    @Test
    void downloadsImportsAndAlwaysClosesExternalSession() {
        byte[] ics = "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"
                .getBytes(StandardCharsets.UTF_8);
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenReturn(ics);
        when(imports.importCalendar(
                        eq(userId),
                        eq("ecampus.ics"),
                        any(InputStream.class),
                        eq(KEEP_MISSING)))
                .thenReturn(new ImportResult(12, 3, 0, 0, 0, 0, List.of()));

        EcampusSyncResponse response = service.sync(userId, "22010000", "pw");

        assertThat(response.scheduleCount()).isEqualTo(12);
        assertThat(response.documentCount()).isZero();
        assertThat(response.partial()).isFalse();
        verify(session).close();
    }

    @Test
    void closesExternalSessionWhenDownloadFails() {
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session))
                .thenThrow(new EcampusCalendarExportException("ECAMPUS_EXPORT_FAILED"));

        assertThatThrownBy(() -> service.sync(userId, "22010000", "pw"))
                .isInstanceOf(EcampusCalendarExportException.class);

        verify(session).close();
    }

    @Test
    void closesExternalSessionWhenImportFails() {
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenReturn(new byte[] {1});
        when(imports.importCalendar(
                        eq(userId),
                        eq("ecampus.ics"),
                        any(InputStream.class),
                        eq(KEEP_MISSING)))
                .thenThrow(new IllegalStateException("import failed"));

        assertThatThrownBy(() -> service.sync(userId, "22010000", "pw"))
                .isInstanceOf(IllegalStateException.class);

        verify(session).close();
    }
}
