package com.serinder.calendarimport;

public class ConcurrentImportException extends RuntimeException {
    public ConcurrentImportException() {
        super("IMPORT_IN_PROGRESS");
    }
}
