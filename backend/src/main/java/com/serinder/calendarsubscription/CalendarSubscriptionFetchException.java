package com.serinder.calendarsubscription;

class CalendarSubscriptionFetchException extends RuntimeException {
    private final String code;

    CalendarSubscriptionFetchException(String code) {
        super(code);
        this.code = code;
    }

    String getCode() { return code; }
}
