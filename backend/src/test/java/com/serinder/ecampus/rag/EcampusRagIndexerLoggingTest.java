package com.serinder.ecampus.rag;

import static org.assertj.core.api.Assertions.assertThat;

import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import java.net.URI;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;

class EcampusRagIndexerLoggingTest {

    @Test
    void logsIndexedDocumentIdentityAndVisibleTitleWithoutBody() {
        UUID userId = UUID.randomUUID();
        CollectedDocument document = document(
                "ubboard:article:501:9001",
                "테스트\r\n컴퓨터구조",
                "중간고사\n안내",
                "시험 범위는 1장부터 5장입니다.");
        EcampusDocumentIndexTransaction transactions =
                new StubIndexTransaction(
                        EcampusDocumentIndexTransaction.IndexOneResult.INDEXED,
                        null);
        EcampusRagIndexer indexer = new EcampusRagIndexer(transactions);

        String diagnostics = captureLogs(() -> {
            IndexingResult result = indexer.index(userId, List.of(document));
            assertThat(result).isEqualTo(new IndexingResult(1, 0, 0));
        });

        assertThat(diagnostics)
                .contains(
                        "stage=document-index-item result=indexed sourceType=NOTICE "
                                + "externalId=ubboard:article:501:9001 "
                                + "courseName=\"테스트 컴퓨터구조\" title=\"중간고사 안내\"")
                .contains("stage=document-index-summary result=success indexed=1 unchanged=0 failed=0")
                .doesNotContain(document.body())
                .doesNotContain("\r");
    }

    @Test
    void logsFailedDocumentIdentityWithoutProviderMessageOrBody() {
        UUID userId = UUID.randomUUID();
        CollectedDocument document = document(
                "ubboard:article:501:9002",
                "테스트 컴퓨터구조",
                "실패 공지",
                "외부에 노출되면 안 되는 공지 본문");
        EcampusDocumentIndexTransaction transactions =
                new StubIndexTransaction(
                        null,
                        new IllegalStateException("private-provider-message"));
        EcampusRagIndexer indexer = new EcampusRagIndexer(transactions);

        String diagnostics = captureLogs(() -> {
            IndexingResult result = indexer.index(userId, List.of(document));
            assertThat(result).isEqualTo(new IndexingResult(0, 0, 1));
        });

        assertThat(diagnostics)
                .contains(
                        "stage=document-index-item result=failed sourceType=NOTICE "
                                + "externalId=ubboard:article:501:9002 "
                                + "courseName=\"테스트 컴퓨터구조\" title=\"실패 공지\" "
                                + "failureType=IllegalStateException")
                .contains("stage=document-index-summary result=partial indexed=0 unchanged=0 failed=1")
                .doesNotContain(document.body())
                .doesNotContain("private-provider-message");
    }

    private String captureLogs(Runnable action) {
        Logger logger = (Logger) LoggerFactory.getLogger(EcampusRagIndexer.class);
        ListAppender<ILoggingEvent> appender = new ListAppender<>();
        appender.start();
        logger.addAppender(appender);
        try {
            action.run();
        } finally {
            logger.detachAppender(appender);
            appender.stop();
        }
        return appender.list.stream()
                .map(ILoggingEvent::getFormattedMessage)
                .reduce((left, right) -> left + "\n" + right)
                .orElse("");
    }

    private CollectedDocument document(
            String externalId,
            String courseName,
            String title,
            String body) {
        return new CollectedDocument(
                EcampusSourceType.NOTICE,
                externalId,
                "10",
                courseName,
                title,
                body,
                URI.create(
                        "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=501&bwid=9001"));
    }

    private static final class StubIndexTransaction
            extends EcampusDocumentIndexTransaction {
        private final IndexOneResult result;
        private final RuntimeException failure;

        private StubIndexTransaction(
                IndexOneResult result,
                RuntimeException failure) {
            super(null, null, null, null, null, null);
            this.result = result;
            this.failure = failure;
        }

        @Override
        public IndexOneResult indexOne(UUID userId, CollectedDocument collected) {
            if (failure != null) {
                throw failure;
            }
            return result;
        }
    }
}
