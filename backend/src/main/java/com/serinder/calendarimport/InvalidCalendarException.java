package com.serinder.calendarimport;

public class InvalidCalendarException extends RuntimeException {
    private final String code;

    public InvalidCalendarException(String code) {
        super(code);
        this.code = code;
    }

    public String getCode() {
        return code;
    }
}
