package com.serinder.calendarimport;

public class CalendarImportFailedException extends RuntimeException {
    public CalendarImportFailedException() {
        super("IMPORT_FAILED");
    }
}
