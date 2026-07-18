package com.serinder.calendarsubscription;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
class CalendarSubscriptionScheduler {
    private final CalendarSubscriptionService subscriptions;

    CalendarSubscriptionScheduler(CalendarSubscriptionService subscriptions) {
        this.subscriptions = subscriptions;
    }

    @Scheduled(fixedDelayString = "${serinder.calendar-subscription.refresh-interval-ms:3600000}")
    void refreshSubscriptions() {
        subscriptions.refreshAllActive();
    }
}
