package com.serinder.calendarimport;

import com.serinder.calendarimport.model.ImportResult;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.transaction.support.TransactionSynchronization;

final class ImportHistorySuccessSynchronization implements TransactionSynchronization {
    private static final Logger log = LoggerFactory.getLogger(ImportHistorySuccessSynchronization.class);

    private final ImportHistoryService histories;
    private final UUID userId;
    private final UUID historyId;
    private final ImportResult result;

    ImportHistorySuccessSynchronization(
            ImportHistoryService histories, UUID userId, UUID historyId, ImportResult result) {
        this.histories = histories;
        this.userId = userId;
        this.historyId = historyId;
        this.result = result;
    }

    @Override
    public void afterCommit() {
        try {
            histories.succeed(userId, historyId, result);
        } catch (RuntimeException exception) {
            log.warn("calendar-import history finalization failed");
            try {
                histories.fail(userId, historyId, "HISTORY_FINALIZE_FAILED");
            } catch (RuntimeException ignored) {
                log.warn("calendar-import history finalization fallback failed");
            }
        }
    }

    @Override
    public void afterCompletion(int status) {
        if (status != STATUS_COMMITTED) {
            try {
                histories.fail(userId, historyId, "IMPORT_ROLLED_BACK");
            } catch (RuntimeException ignored) {
                log.warn("calendar-import rollback history finalization failed");
            }
        }
    }
}
