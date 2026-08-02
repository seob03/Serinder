package com.serinder.calendarsubscription;

import com.serinder.calendarimport.CalendarImportLock;
import com.serinder.calendarimport.CalendarImportService;
import com.serinder.calendarimport.MissingEventPolicy;
import com.serinder.calendarimport.model.ImportResult;
import com.serinder.common.ResourceNotFoundException;
import java.io.ByteArrayInputStream;
import java.time.Instant;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
class CalendarSubscriptionRefreshTransactionService {
    private final CalendarSubscriptionRepository subscriptions;
    private final CalendarImportService imports;
    private final CalendarImportLock lock;

    CalendarSubscriptionRefreshTransactionService(
            CalendarSubscriptionRepository subscriptions,
            CalendarImportService imports,
            CalendarImportLock lock) {
        this.subscriptions = subscriptions;
        this.imports = imports;
        this.lock = lock;
    }

    @Transactional
    CalendarSubscriptionResponse importIfCurrent(
            UUID userId, CalendarSubscriptionVersion expectedVersion, byte[] content) {
        lock.acquire(userId);
        CalendarSubscription current = subscriptions.findByUserId(userId)
                .filter(CalendarSubscription::isActive)
                .orElseThrow(ResourceNotFoundException::new);
        if (!expectedVersion.matches(current)) {
            return CalendarSubscriptionResponse.from(current, null);
        }

        ImportResult result = imports.importCalendar(
                userId,
                "calendar-subscription.ics",
                new ByteArrayInputStream(content),
                MissingEventPolicy.KEEP_MISSING);
        current.refreshed(Instant.now());
        return CalendarSubscriptionResponse.from(subscriptions.save(current), result);
    }

    @Transactional
    void recordFailureIfCurrent(
            UUID userId, CalendarSubscriptionVersion expectedVersion, String code) {
        lock.acquire(userId);
        subscriptions.findByUserId(userId)
                .filter(expectedVersion::matches)
                .ifPresent(subscription -> {
                    subscription.failed(code, Instant.now());
                    subscriptions.save(subscription);
                });
    }
}
