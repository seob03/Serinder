package com.serinder.ecampus.rag;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.when;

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
    void logsFailedDocumentIdentityAndFailureTypeWithoutContentOrMessage() {
        EcampusDocumentIndexTransaction transactions =
                org.mockito.Mockito.mock(EcampusDocumentIndexTransaction.class);
        UUID userId = UUID.randomUUID();
        CollectedDocument document = new CollectedDocument(
                EcampusSourceType.ASSIGNMENT,
                "assign:123",
                "course:10",
                "테스트 과목",
                "테스트 과제",
                "private-assignment-body",
                URI.create("https://ecampus.sejong.ac.kr/mod/assign/view.php?id=123"));
        when(transactions.indexOne(userId, document))
                .thenThrow(new IllegalStateException("private-provider-message"));
        EcampusRagIndexer indexer = new EcampusRagIndexer(transactions);
        Logger logger = (Logger) LoggerFactory.getLogger(EcampusRagIndexer.class);
        ListAppender<ILoggingEvent> appender = new ListAppender<>();
        appender.start();
        logger.addAppender(appender);

        try {
            IndexingResult result = indexer.index(userId, List.of(document));
            assertThat(result).isEqualTo(new IndexingResult(0, 0, 1));
        } finally {
            logger.detachAppender(appender);
            appender.stop();
        }

        String diagnostics = appender.list.stream()
                .map(ILoggingEvent::getFormattedMessage)
                .reduce((left, right) -> left + "\n" + right)
                .orElse("");
        assertThat(diagnostics)
                .contains(
                        "stage=document-index-item result=failed sourceType=ASSIGNMENT "
                                + "externalId=assign:123 failureType=IllegalStateException")
                .contains("stage=document-index-summary result=partial indexed=0 unchanged=0 failed=1")
                .doesNotContain("private-assignment-body")
                .doesNotContain("private-provider-message");
    }
}
