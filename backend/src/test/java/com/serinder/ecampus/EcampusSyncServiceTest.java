package com.serinder.ecampus;

import static com.serinder.calendarimport.MissingEventPolicy.KEEP_MISSING;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.serinder.calendarimport.CalendarImportService;
import com.serinder.calendarimport.model.ImportResult;
import com.serinder.ecampus.rag.CollectedDocument;
import com.serinder.ecampus.rag.ContentCollectionFailure;
import com.serinder.ecampus.rag.ContentCollectionResult;
import com.serinder.ecampus.rag.EcampusContentCollector;
import com.serinder.ecampus.rag.EcampusRagIndexer;
import com.serinder.ecampus.rag.EcampusSourceType;
import com.serinder.ecampus.rag.IndexingResult;
import java.io.InputStream;
import java.net.URI;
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
    @Mock EcampusContentCollector contentCollector;
    @Mock EcampusRagIndexer ragIndexer;
    @Mock EcampusHttpSession session;

    private EcampusSyncService service;
    private UUID userId;

    @BeforeEach
    void setUp() {
        service = new EcampusSyncService(
                authenticator,
                calendarExport,
                imports,
                contentCollector,
                ragIndexer);
        userId = UUID.randomUUID();
    }

    @Test
    void importsSchedulesAndIndexesDocumentsUsingTheSameSession() {
        byte[] ics = "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"
                .getBytes(StandardCharsets.UTF_8);
        CollectedDocument document = document("article:1");
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenReturn(ics);
        when(imports.importCalendar(
                        eq(userId),
                        eq("ecampus.ics"),
                        any(InputStream.class),
                        eq(KEEP_MISSING)))
                .thenReturn(new ImportResult(12, 3, 0, 0, 0, 0, List.of()));
        when(contentCollector.collect(session))
                .thenReturn(new ContentCollectionResult(List.of(document), List.of()));
        when(ragIndexer.index(userId, List.of(document)))
                .thenReturn(new IndexingResult(1, 0, 0));

        EcampusSyncResponse response = service.sync(userId, "22010000", "pw");

        assertThat(response.scheduleCount()).isEqualTo(12);
        assertThat(response.documentCount()).isEqualTo(1);
        assertThat(response.partial()).isFalse();
        verify(session).close();
    }

    @Test
    void keepsIndexedDocumentsWhenCalendarDownloadFails() {
        CollectedDocument document = document("article:2");
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session))
                .thenThrow(new EcampusCalendarExportException("ECAMPUS_EXPORT_FAILED"));
        when(contentCollector.collect(session))
                .thenReturn(new ContentCollectionResult(List.of(document), List.of()));
        when(ragIndexer.index(userId, List.of(document)))
                .thenReturn(new IndexingResult(1, 0, 0));

        EcampusSyncResponse response = service.sync(userId, "22010000", "pw");

        assertThat(response).isEqualTo(new EcampusSyncResponse(0, 1, true));
        verify(session).close();
    }

    @Test
    void keepsScheduleResultWhenDocumentCollectionIsPartial() {
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenReturn(new byte[] {1});
        when(imports.importCalendar(
                        eq(userId),
                        eq("ecampus.ics"),
                        any(InputStream.class),
                        eq(KEEP_MISSING)))
                .thenReturn(new ImportResult(7, 0, 0, 0, 0, 0, List.of()));
        when(contentCollector.collect(session)).thenReturn(new ContentCollectionResult(
                List.of(document("quiz:3")),
                List.of(new ContentCollectionFailure(
                        EcampusSourceType.NOTICE,
                        "article:failed",
                        "FETCH_FAILED"))));
        when(ragIndexer.index(eq(userId), any()))
                .thenReturn(new IndexingResult(0, 1, 0));

        EcampusSyncResponse response = service.sync(userId, "22010000", "pw");

        assertThat(response).isEqualTo(new EcampusSyncResponse(7, 1, true));
        verify(session).close();
    }

    @Test
    void reportsIndexingFailureWithoutDiscardingImportedSchedules() {
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenReturn(new byte[] {1});
        when(imports.importCalendar(
                        eq(userId),
                        eq("ecampus.ics"),
                        any(InputStream.class),
                        eq(KEEP_MISSING)))
                .thenReturn(new ImportResult(5, 0, 0, 0, 0, 0, List.of()));
        when(contentCollector.collect(session)).thenReturn(new ContentCollectionResult(
                List.of(document("assign:4")), List.of()));
        when(ragIndexer.index(eq(userId), any()))
                .thenReturn(new IndexingResult(0, 0, 1));

        EcampusSyncResponse response = service.sync(userId, "22010000", "pw");

        assertThat(response).isEqualTo(new EcampusSyncResponse(5, 0, true));
        verify(session).close();
    }

    @Test
    void succeedsWithSchedulesAndZeroDocumentsWhenNoneAreFound() {
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenReturn(new byte[] {1});
        when(imports.importCalendar(
                        eq(userId),
                        eq("ecampus.ics"),
                        any(InputStream.class),
                        eq(KEEP_MISSING)))
                .thenReturn(new ImportResult(4, 0, 0, 0, 0, 0, List.of()));
        when(contentCollector.collect(session))
                .thenReturn(new ContentCollectionResult(List.of(), List.of()));
        when(ragIndexer.index(userId, List.of()))
                .thenReturn(new IndexingResult(0, 0, 0));

        EcampusSyncResponse response = service.sync(userId, "22010000", "pw");

        assertThat(response).isEqualTo(new EcampusSyncResponse(4, 0, false));
        verify(session).close();
    }

    @Test
    void authenticationFailureStillAbortsTheWholeSync() {
        EcampusAuthenticationException failure =
                new EcampusAuthenticationException("ECAMPUS_INVALID_CREDENTIALS");
        when(authenticator.authenticate("22010000", "pw")).thenThrow(failure);

        org.assertj.core.api.Assertions.assertThatThrownBy(
                        () -> service.sync(userId, "22010000", "pw"))
                .isSameAs(failure);
    }

    private CollectedDocument document(String externalId) {
        return new CollectedDocument(
                EcampusSourceType.NOTICE,
                externalId,
                "course:1",
                "테스트 과목",
                "테스트 공지",
                "테스트 본문",
                URI.create(
                        "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=1"));
    }
}
