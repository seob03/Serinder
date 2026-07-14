package com.serinder.calendarimport;

public class ImportTooLargeException extends RuntimeException {
    public ImportTooLargeException() {
        super("IMPORT_TOO_LARGE");
    }
}
