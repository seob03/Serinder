package com.serinder.calendarimport;

import com.serinder.calendarimport.model.ImportResult;
import java.time.Instant;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

@Service
public class ImportHistoryService {
    private final ImportHistoryRepository histories;

    ImportHistoryService(ImportHistoryRepository histories) {
        this.histories = histories;
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public ImportHistory start(UUID userId, String originalFilename) {
        return histories.saveAndFlush(new ImportHistory(
                UUID.randomUUID(), userId, originalFilename, ImportHistory.Status.PROCESSING, Instant.now()));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void succeed(UUID userId, UUID historyId, ImportResult result) {
        ImportHistory history = require(userId, historyId);
        history.succeed(result.created(), result.updated(), result.archived(), result.skipped());
        histories.saveAndFlush(history);
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void fail(UUID userId, UUID historyId, String errorCode) {
        ImportHistory history = require(userId, historyId);
        history.fail(errorCode);
        histories.saveAndFlush(history);
    }

    private ImportHistory require(UUID userId, UUID historyId) {
        return histories.findByIdAndUserId(historyId, userId)
                .orElseThrow(() -> new IllegalStateException("Import history not found"));
    }
}
