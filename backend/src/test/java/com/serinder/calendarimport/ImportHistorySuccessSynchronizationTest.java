package com.serinder.calendarimport;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.serinder.calendarimport.model.ImportResult;
import java.io.ByteArrayInputStream;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

@ExtendWith(MockitoExtension.class)
class ImportHistorySuccessSynchronizationTest {
    @Mock ImportHistoryService histories;
    @Mock CalendarImportTransactionService transactions;

    private UUID userId;
    private UUID historyId;
    private ImportResult result;

    @BeforeEach
    void setUp() {
        userId = UUID.randomUUID();
        historyId = UUID.randomUUID();
        result = new ImportResult(1, 1, 0, 0, 0, 0, List.of());
    }

    @Test
    void afterCommitSwallowsBothSuccessAndFallbackHistoryFailures() {
        doThrow(new IllegalStateException("success unavailable"))
                .when(histories).succeed(userId, historyId, result);
        doThrow(new IllegalStateException("fallback unavailable"))
                .when(histories).fail(userId, historyId, "HISTORY_FINALIZE_FAILED");

        assertThatCode(() -> new ImportHistorySuccessSynchronization(histories, userId, historyId, result)
                        .afterCommit())
                .doesNotThrowAnyException();

        verify(histories).succeed(userId, historyId, result);
        verify(histories).fail(userId, historyId, "HISTORY_FINALIZE_FAILED");
    }

    @Test
    void rollbackCompletionSwallowsHistoryFailure() {
        doThrow(new IllegalStateException("rollback history unavailable"))
                .when(histories).fail(userId, historyId, "IMPORT_ROLLED_BACK");

        assertThatCode(() -> new ImportHistorySuccessSynchronization(histories, userId, historyId, result)
                        .afterCompletion(ImportHistorySuccessSynchronization.STATUS_ROLLED_BACK))
                .doesNotThrowAnyException();

        verify(histories).fail(userId, historyId, "IMPORT_ROLLED_BACK");
    }

    @Test
    void immediateSuccessFailureKeepsTheExistingSanitizedImportFailureBehavior() {
        CalendarImportService service = new CalendarImportService(histories, transactions);
        ImportHistory history = new ImportHistory(
                historyId, userId, "calendar.ics", ImportHistory.Status.PROCESSING, Instant.now());
        when(histories.start(userId, "calendar.ics")).thenReturn(history);
        when(transactions.importSnapshot(eq(userId), eq(historyId), any(), eq(MissingEventPolicy.KEEP_MISSING)))
                .thenReturn(result);
        doThrow(new IllegalStateException("success unavailable"))
                .when(histories).succeed(userId, historyId, result);

        assertThatThrownBy(() -> service.importCalendar(
                        userId,
                        "calendar.ics",
                        new ByteArrayInputStream("calendar".getBytes()),
                        MissingEventPolicy.KEEP_MISSING))
                .isInstanceOf(CalendarImportFailedException.class)
                .hasMessage("IMPORT_FAILED");

        verify(histories).fail(userId, historyId, "IMPORT_FAILED");
    }
}
