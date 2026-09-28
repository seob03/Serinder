package com.serinder.ecampus;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.serinder.calendarsubscription.CalendarSubscriptionResponse;
import com.serinder.calendarsubscription.CalendarSubscriptionService;
import com.serinder.ecampus.rag.CollectedDocument;
import com.serinder.ecampus.rag.ContentCollectionFailure;
import com.serinder.ecampus.rag.ContentCollectionResult;
import com.serinder.ecampus.rag.EcampusContentCollector;
import com.serinder.ecampus.rag.EcampusRagIndexer;
import com.serinder.ecampus.rag.EcampusSourceType;
import com.serinder.ecampus.rag.IndexingResult;
import com.serinder.ecampus.rag.parser.EcampusCourseLink;
import com.serinder.ecampus.progress.EcampusLearningProgress;
import com.serinder.ecampus.progress.EcampusLearningProgressCollector;
import com.serinder.ecampus.progress.EcampusLearningProgressService;
import java.net.URI;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.slf4j.LoggerFactory;

@ExtendWith(MockitoExtension.class)
class EcampusScheduleConnectionServiceTest {
    @Mock EcampusAuthenticator authenticator;
    @Mock EcampusCalendarExportClient calendarExport;
    @Mock EcampusContentCollector contentCollector;
    @Mock EcampusCourseCatalog courseCatalog;
    @Mock CalendarSubscriptionService subscriptions;
    @Mock EcampusLearningProgressCollector learningProgressCollector;
    @Mock EcampusLearningProgressService learningProgress;
    @Mock EcampusHttpSession session;

    private EcampusScheduleConnectionService service;
    private UUID userId;

    @BeforeEach
    void setUp() {
        service = new EcampusScheduleConnectionService(
                authenticator,
                calendarExport,
                contentCollector,
                courseCatalog,
                subscriptions,
                learningProgressCollector,
                learningProgress);
        userId = UUID.randomUUID();
    }

    @Test
    void connectsExportedScheduleThroughSubscriptionAndClosesSession() {
        Instant refreshedAt = Instant.parse("2026-08-02T00:00:00Z");
        EcampusCalendarExport exported = new EcampusCalendarExport(
                new byte[] {1, 2, 3}, URI.create("https://example.test/export.ics?token=secret"));
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenReturn(exported);
        List<EcampusCourseLink> courses = List.of(new EcampusCourseLink(
                "3210",
                "Capstone디자인(산학협력프로젝트)",
                URI.create("https://ecampus.sejong.ac.kr/course/view.php?id=3210")));
        when(contentCollector.discoverCourses(session)).thenReturn(courses);
        when(subscriptions.connect(userId, exported.subscriptionUrl(), exported.content()))
                .thenReturn(subscriptionResponse(12, refreshedAt));
        List<EcampusLearningProgress> progress = List.of(new EcampusLearningProgress(
                "3210", "Capstone디자인(산학협력프로젝트)", 28.6, 28.6));
        when(learningProgressCollector.collect(session)).thenReturn(progress);

        EcampusScheduleConnectionResponse response = service.connect(userId, "22010000", "pw");

        assertThat(response).isEqualTo(new EcampusScheduleConnectionResponse(
                12, true, refreshedAt, true, 1));
        verify(courseCatalog).remember(userId, courses);
        verify(subscriptions).connect(userId, exported.subscriptionUrl(), exported.content());
        verify(learningProgress).replace(userId, progress);
        verify(session).close();
    }

    @Test
    void authenticationFailureIsPropagatedWithoutOpeningScheduleDependencies() {
        EcampusAuthenticationException failure =
                new EcampusAuthenticationException("ECAMPUS_INVALID_CREDENTIALS");
        when(authenticator.authenticate("22010000", "pw")).thenThrow(failure);

        org.assertj.core.api.Assertions.assertThatThrownBy(
                        () -> service.connect(userId, "22010000", "pw"))
                .isSameAs(failure);

        verifyNoInteractions(
                calendarExport,
                contentCollector,
                courseCatalog,
                subscriptions,
                learningProgressCollector,
                learningProgress);
    }

    @Test
    void closesSessionAndDoesNotConnectSubscriptionWhenCalendarExportFails() {
        EcampusCalendarExportException failure =
                new EcampusCalendarExportException("ECAMPUS_EXPORT_FAILED");
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenThrow(failure);

        org.assertj.core.api.Assertions.assertThatThrownBy(
                        () -> service.connect(userId, "22010000", "pw"))
                .isSameAs(failure);

        verify(session).close();
        verifyNoInteractions(
                contentCollector,
                courseCatalog,
                subscriptions,
                learningProgressCollector,
                learningProgress);
    }

    @Test
    void closesSessionWhenSubscriptionConnectionFails() {
        EcampusCalendarExport exported = new EcampusCalendarExport(
                new byte[] {1, 2, 3}, URI.create("https://example.test/export.ics?token=secret"));
        IllegalStateException failure = new IllegalStateException("subscription failure");
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenReturn(exported);
        when(contentCollector.discoverCourses(session)).thenReturn(List.of());
        when(subscriptions.connect(userId, exported.subscriptionUrl(), exported.content()))
                .thenThrow(failure);

        org.assertj.core.api.Assertions.assertThatThrownBy(
                        () -> service.connect(userId, "22010000", "pw"))
                .isSameAs(failure);

        verify(session).close();
        verifyNoInteractions(learningProgressCollector, learningProgress);
    }

    @Test
    void dashboardDiscoveryFailureStillConnectsDownloadedSchedule() {
        Instant refreshedAt = Instant.parse("2026-08-02T00:00:00Z");
        EcampusCalendarExport exported = new EcampusCalendarExport(
                new byte[] {1, 2, 3}, URI.create("https://example.test/export.ics?token=secret"));
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenReturn(exported);
        when(contentCollector.discoverCourses(session))
                .thenThrow(new com.serinder.ecampus.rag.EcampusCourseDiscoveryException(
                        "DASHBOARD_FETCH_FAILED"));
        when(subscriptions.connect(userId, exported.subscriptionUrl(), exported.content()))
                .thenReturn(subscriptionResponse(12, refreshedAt));

        EcampusScheduleConnectionResponse response = service.connect(userId, "22010000", "pw");

        assertThat(response).isEqualTo(new EcampusScheduleConnectionResponse(
                12, true, refreshedAt, true, 0));
        verifyNoInteractions(courseCatalog);
        verify(subscriptions).connect(userId, exported.subscriptionUrl(), exported.content());
        verify(learningProgress).replace(userId, List.of());
        verify(session).close();
    }

    @Test
    void learningProgressFailureDoesNotUndoConnectedSchedule() {
        Instant refreshedAt = Instant.parse("2026-08-02T00:00:00Z");
        EcampusCalendarExport exported = new EcampusCalendarExport(
                new byte[] {1, 2, 3}, URI.create("https://example.test/export.ics?token=secret"));
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(calendarExport.download(session)).thenReturn(exported);
        when(contentCollector.discoverCourses(session)).thenReturn(List.of());
        when(subscriptions.connect(userId, exported.subscriptionUrl(), exported.content()))
                .thenReturn(subscriptionResponse(12, refreshedAt));
        when(learningProgressCollector.collect(session))
                .thenThrow(new EcampusHttpException("ECAMPUS_LEARNING_PROGRESS_FETCH_FAILED"));

        EcampusScheduleConnectionResponse response = service.connect(userId, "22010000", "pw");

        assertThat(response).isEqualTo(new EcampusScheduleConnectionResponse(
                12, true, refreshedAt, false, 0));
        verifyNoInteractions(learningProgress);
        verify(session).close();
    }

    private static CalendarSubscriptionResponse subscriptionResponse(int processed, Instant refreshedAt) {
        return new CalendarSubscriptionResponse(
                true, "https://••••••", true, refreshedAt, null, null,
                processed, processed, 0, 0, 0, 0);
    }
}

@ExtendWith(MockitoExtension.class)
class EcampusDocumentSyncServiceTest {
    @Mock EcampusAuthenticator authenticator;
    @Mock EcampusContentCollector contentCollector;
    @Mock EcampusRagIndexer ragIndexer;
    @Mock EcampusHttpSession session;

    private EcampusDocumentSyncService service;
    private UUID userId;

    @BeforeEach
    void setUp() {
        service = new EcampusDocumentSyncService(authenticator, contentCollector, ragIndexer);
        userId = UUID.randomUUID();
    }

    @Test
    void indexesCollectedDocumentsAndClosesSession() {
        CollectedDocument document = document("article:1", "safe document body");
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(contentCollector.collect(session))
                .thenReturn(new ContentCollectionResult(List.of(document), List.of()));
        when(ragIndexer.index(userId, List.of(document)))
                .thenReturn(new IndexingResult(1, 0, 0));

        EcampusDocumentSyncResponse response = service.sync(userId, "22010000", "pw");

        assertThat(response).isEqualTo(new EcampusDocumentSyncResponse(1, false));
        verify(ragIndexer).index(userId, List.of(document));
        verify(session).close();
    }

    @Test
    void reportsCollectionAndIndexingPartialResultsWithoutLoggingDocumentContent() {
        CollectedDocument document = document("article:safe-id", "private-document-body");
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(contentCollector.collect(session)).thenReturn(new ContentCollectionResult(
                List.of(document),
                List.of(new ContentCollectionFailure(
                        EcampusSourceType.ASSIGNMENT, "assign:failed", "FETCH_FAILED"))));
        when(ragIndexer.index(userId, List.of(document)))
                .thenReturn(new IndexingResult(0, 0, 1));
        Logger logger = (Logger) LoggerFactory.getLogger(EcampusDocumentSyncService.class);
        ListAppender<ILoggingEvent> appender = new ListAppender<>();
        appender.start();
        logger.addAppender(appender);

        try {
            EcampusDocumentSyncResponse response = service.sync(userId, "22010000", "pw");

            assertThat(response).isEqualTo(new EcampusDocumentSyncResponse(0, true));
        } finally {
            logger.detachAppender(appender);
            appender.stop();
        }

        String diagnostics = appender.list.stream()
                .map(ILoggingEvent::getFormattedMessage)
                .reduce((left, right) -> left + "\n" + right)
                .orElse("");
        assertThat(diagnostics)
                .contains("stage=document-collection result=partial discovered=1 failed=1")
                .contains("failureSummary={ASSIGNMENT:FETCH_FAILED=1}")
                .contains("stage=document-index result=partial indexed=0 unchanged=0 failed=1")
                .doesNotContain("private-document-body")
                .doesNotContain("22010000")
                .doesNotContain("pw");
        verify(session).close();
    }

    @Test
    void authenticationFailureIsPropagatedWithoutCollectingDocuments() {
        EcampusAuthenticationException failure =
                new EcampusAuthenticationException("ECAMPUS_INVALID_CREDENTIALS");
        when(authenticator.authenticate("22010000", "pw")).thenThrow(failure);

        org.assertj.core.api.Assertions.assertThatThrownBy(
                        () -> service.sync(userId, "22010000", "pw"))
                .isSameAs(failure);

        verifyNoInteractions(contentCollector, ragIndexer);
    }

    @Test
    void closesSessionAndDoesNotIndexWhenDocumentCollectionFails() {
        IllegalStateException failure = new IllegalStateException("collection failure");
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(contentCollector.collect(session)).thenThrow(failure);

        org.assertj.core.api.Assertions.assertThatThrownBy(
                        () -> service.sync(userId, "22010000", "pw"))
                .isSameAs(failure);

        verify(session).close();
        verifyNoInteractions(ragIndexer);
    }

    @Test
    void closesSessionWhenDocumentIndexingFails() {
        CollectedDocument document = document("article:1", "safe document body");
        IllegalStateException failure = new IllegalStateException("indexing failure");
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(contentCollector.collect(session))
                .thenReturn(new ContentCollectionResult(List.of(document), List.of()));
        when(ragIndexer.index(userId, List.of(document))).thenThrow(failure);

        org.assertj.core.api.Assertions.assertThatThrownBy(
                        () -> service.sync(userId, "22010000", "pw"))
                .isSameAs(failure);

        verify(session).close();
    }

    private static CollectedDocument document(String externalId, String content) {
        return new CollectedDocument(
                EcampusSourceType.NOTICE,
                externalId,
                "course:1",
                "테스트 과목",
                "테스트 공지",
                content,
                URI.create("https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=1"));
    }
}

@ExtendWith(MockitoExtension.class)
class EcampusNoticeSyncServiceTest {
    @Mock EcampusAuthenticator authenticator;
    @Mock EcampusContentCollector contentCollector;
    @Mock EcampusRagIndexer ragIndexer;
    @Mock EcampusHttpSession session;

    private EcampusNoticeSyncService service;
    private UUID userId;

    @BeforeEach
    void setUp() {
        service = new EcampusNoticeSyncService(authenticator, contentCollector, ragIndexer);
        userId = UUID.randomUUID();
    }

    @Test
    void indexesOnlyCollectedNoticesAndClosesSession() {
        CollectedDocument notice = notice("article:1");
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(contentCollector.collectNotices(session))
                .thenReturn(new ContentCollectionResult(List.of(notice), List.of()));
        when(ragIndexer.index(userId, List.of(notice)))
                .thenReturn(new IndexingResult(0, 1, 0));

        EcampusNoticeSyncResponse response = service.sync(userId, "22010000", "pw");

        assertThat(response).isEqualTo(new EcampusNoticeSyncResponse(1, false));
        verify(contentCollector).collectNotices(session);
        verify(ragIndexer).index(userId, List.of(notice));
        verify(session).close();
    }

    @Test
    void reportsPartialWhenNoticeCollectionOrIndexingFails() {
        CollectedDocument notice = notice("article:1");
        when(authenticator.authenticate("22010000", "pw")).thenReturn(session);
        when(contentCollector.collectNotices(session)).thenReturn(new ContentCollectionResult(
                List.of(notice),
                List.of(new ContentCollectionFailure(
                        EcampusSourceType.NOTICE, "article:failed", "FETCH_FAILED"))));
        when(ragIndexer.index(userId, List.of(notice)))
                .thenReturn(new IndexingResult(0, 1, 1));

        EcampusNoticeSyncResponse response = service.sync(userId, "22010000", "pw");

        assertThat(response).isEqualTo(new EcampusNoticeSyncResponse(1, true));
        verify(session).close();
    }

    private static CollectedDocument notice(String externalId) {
        return new CollectedDocument(
                EcampusSourceType.NOTICE,
                externalId,
                "course:1",
                "테스트 과목",
                "테스트 공지",
                "공지 본문",
                URI.create("https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=1"));
    }
}
