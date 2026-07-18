package com.serinder.calendarsubscription;

public class CalendarSubscriptionRefreshException extends RuntimeException {
    public CalendarSubscriptionRefreshException() {
        super("CALENDAR_REFRESH_FAILED");
    }
}
