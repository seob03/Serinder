package com.serinder.calendarimport;

import com.serinder.calendarimport.model.ImportResult;
import java.io.IOException;
import java.io.InputStream;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.transaction.support.TransactionSynchronizationManager;

@Service
public class CalendarImportService {
    static final long MAX_FILE_BYTES = 5L * 1024 * 1024;

    private final ImportHistoryService histories;
    private final CalendarImportTransactionService transactions;

    CalendarImportService(ImportHistoryService histories, CalendarImportTransactionService transactions) {
        this.histories = histories;
        this.transactions = transactions;
    }

    public ImportResult importCalendar(UUID userId, MultipartFile file) {
        if (file.getSize() > MAX_FILE_BYTES) {
            throw new ImportTooLargeException();
        }
        return importCalendar(
                userId,
                safeFilename(file.getOriginalFilename()),
                () -> file.getInputStream(),
                MissingEventPolicy.ARCHIVE_MISSING);
    }

    public ImportResult importCalendar(UUID userId, String sourceName, InputStream input) {
        return importCalendar(
                userId,
                safeFilename(sourceName),
                () -> input,
                MissingEventPolicy.ARCHIVE_MISSING);
    }

    public ImportResult importCalendar(
            UUID userId,
            String sourceName,
            InputStream input,
            MissingEventPolicy missingEventPolicy) {
        return importCalendar(
                userId,
                safeFilename(sourceName),
                () -> input,
                missingEventPolicy);
    }

    private ImportResult importCalendar(
            UUID userId,
            String filename,
            InputSupplier inputSupplier,
            MissingEventPolicy missingEventPolicy) {
        ImportHistory history;
        try {
            history = histories.start(userId, filename);
        } catch (RuntimeException exception) {
            throw new CalendarImportFailedException();
        }
        try (InputStream input = inputSupplier.open()) {
            ImportResult result = transactions.importSnapshot(
                    userId, history.getId(), input, missingEventPolicy);
            recordSuccessAfterTransactionCompletion(userId, history.getId(), result);
            return result;
        } catch (RuntimeException exception) {
            histories.fail(userId, history.getId(), errorCode(exception));
            if (exception instanceof InvalidCalendarException
                    || exception instanceof ConcurrentImportException
                    || exception instanceof ImportTooLargeException) {
                throw exception;
            }
            throw new CalendarImportFailedException();
        } catch (IOException exception) {
            histories.fail(userId, history.getId(), "READ_FAILED");
            throw new CalendarImportFailedException();
        }
    }

    private String safeFilename(String originalFilename) {
        String filename = StringUtils.cleanPath(originalFilename == null ? "calendar.ics" : originalFilename);
        if (filename.length() > 255) {
            return filename.substring(filename.length() - 255);
        }
        return filename;
    }

    private String errorCode(RuntimeException exception) {
        if (exception instanceof InvalidCalendarException invalid) {
            return invalid.getCode();
        }
        if (exception instanceof ConcurrentImportException) {
            return "IMPORT_IN_PROGRESS";
        }
        return "IMPORT_FAILED";
    }

    private void recordSuccessAfterTransactionCompletion(
            UUID userId, UUID historyId, ImportResult result) {
        if (!TransactionSynchronizationManager.isActualTransactionActive()) {
            histories.succeed(userId, historyId, result);
            return;
        }
        TransactionSynchronizationManager.registerSynchronization(
                new ImportHistorySuccessSynchronization(histories, userId, historyId, result));
    }

    @FunctionalInterface
    private interface InputSupplier {
        InputStream open() throws IOException;
    }
}
