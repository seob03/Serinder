package com.serinder.calendarsubscription;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.serinder.calendarimport.model.ImportResult;
import java.time.Instant;

@JsonInclude(JsonInclude.Include.NON_NULL)
public record CalendarSubscriptionResponse(
        boolean configured,
        String maskedUrl,
        Boolean active,
        Instant lastRefreshedAt,
        String lastError,
        Instant lastErrorAt,
        Integer processed,
        Integer created,
        Integer updated,
        Integer archived,
        Integer restored,
        Integer skipped) {
    private static final String MASKED_URL = "https://••••••";

    static CalendarSubscriptionResponse unconfigured() {
        return new CalendarSubscriptionResponse(
                false, null, null, null, null, null,
                null, null, null, null, null, null);
    }

    static CalendarSubscriptionResponse from(CalendarSubscription subscription, ImportResult result) {
        return new CalendarSubscriptionResponse(
                true,
                MASKED_URL,
                subscription.isActive(),
                subscription.getLastRefreshedAt(),
                subscription.getLastError(),
                subscription.getLastErrorAt(),
                result == null ? null : result.processed(),
                result == null ? null : result.created(),
                result == null ? null : result.updated(),
                result == null ? null : result.archived(),
                result == null ? null : result.restored(),
                result == null ? null : result.skipped());
    }
}
