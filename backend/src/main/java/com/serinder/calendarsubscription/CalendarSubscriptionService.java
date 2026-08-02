package com.serinder.calendarsubscription;

import com.serinder.calendarimport.CalendarImportService;
import com.serinder.calendarimport.CalendarImportLock;
import com.serinder.calendarimport.ConcurrentImportException;
import com.serinder.calendarimport.ImportTooLargeException;
import com.serinder.calendarimport.InvalidCalendarException;
import com.serinder.calendarimport.MissingEventPolicy;
import com.serinder.calendarimport.model.ImportResult;
import com.serinder.common.ResourceNotFoundException;
import java.io.ByteArrayInputStream;
import java.net.URI;
import java.time.Instant;
import java.util.Optional;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class CalendarSubscriptionService {
    private final CalendarSubscriptionRepository subscriptions;
    private final CalendarSubscriptionUrlCipher cipher;
    private final CalendarSubscriptionUrlValidator validator;
    private final CalendarSubscriptionFetcher fetcher;
    private final CalendarImportService imports;
    private final CalendarImportLock lock;
    private final CalendarSubscriptionRefreshTransactionService refreshTransactions;

    CalendarSubscriptionService(
            CalendarSubscriptionRepository subscriptions,
            CalendarSubscriptionUrlCipher cipher,
            CalendarSubscriptionUrlValidator validator,
            CalendarSubscriptionFetcher fetcher,
            CalendarImportService imports,
            CalendarImportLock lock,
            CalendarSubscriptionRefreshTransactionService refreshTransactions) {
        this.subscriptions = subscriptions;
        this.cipher = cipher;
        this.validator = validator;
        this.fetcher = fetcher;
        this.imports = imports;
        this.lock = lock;
        this.refreshTransactions = refreshTransactions;
    }

    @Transactional(readOnly = true)
    public CalendarSubscriptionResponse get(UUID userId) {
        return subscriptions.findByUserId(userId)
                .map(subscription -> CalendarSubscriptionResponse.from(subscription, null))
                .orElseGet(CalendarSubscriptionResponse::unconfigured);
    }

    @Transactional
    public CalendarSubscriptionResponse save(UUID userId, String rawUrl) {
        URI uri = validator.validate(rawUrl);
        CalendarSubscriptionUrlCipher.EncryptedUrl encrypted = cipher.encrypt(uri.toString());
        lock.acquire(userId);
        Instant now = Instant.now();
        Optional<CalendarSubscription> existing = subscriptions.findByUserId(userId);
        CalendarSubscription subscription;
        if (existing.isPresent()) {
            subscription = existing.get();
            subscription.replaceUrl(encrypted.ciphertext(), encrypted.iv(), now);
        } else {
            subscription = new CalendarSubscription(
                    UUID.randomUUID(), userId, encrypted.ciphertext(), encrypted.iv(), now);
        }
        return CalendarSubscriptionResponse.from(subscriptions.save(subscription), null);
    }

    @Transactional
    public CalendarSubscriptionResponse connect(UUID userId, URI subscriptionUrl, byte[] initialCalendar) {
        URI validated = validator.validate(subscriptionUrl.toString());
        lock.acquire(userId);
        ImportResult result = imports.importCalendar(
                userId,
                "ecampus-subscription.ics",
                new ByteArrayInputStream(initialCalendar),
                MissingEventPolicy.KEEP_MISSING);
        CalendarSubscriptionUrlCipher.EncryptedUrl encrypted = cipher.encrypt(validated.toString());
        Instant now = Instant.now();
        CalendarSubscription subscription = replaceOrCreate(userId, encrypted, now);
        subscription.refreshed(now);
        return CalendarSubscriptionResponse.from(subscriptions.save(subscription), result);
    }

    @Transactional
    public void delete(UUID userId) {
        lock.acquire(userId);
        subscriptions.deleteByUserId(userId);
    }

    public CalendarSubscriptionResponse refresh(UUID userId) {
        CalendarSubscription subscription = subscriptions.findByUserId(userId)
                .filter(CalendarSubscription::isActive)
                .orElseThrow(ResourceNotFoundException::new);
        CalendarSubscriptionVersion version = CalendarSubscriptionVersion.from(subscription);
        try {
            String decryptedUrl = cipher.decrypt(subscription.getEncryptedUrl(), subscription.getEncryptionIv());
            URI uri = validator.validate(decryptedUrl);
            byte[] content = fetcher.fetch(uri);
            return refreshTransactions.importIfCurrent(userId, version, content);
        } catch (RuntimeException exception) {
            refreshTransactions.recordFailureIfCurrent(userId, version, errorCode(exception));
            throw new CalendarSubscriptionRefreshException();
        }
    }

    public void refreshAllActive() {
        for (CalendarSubscription subscription : subscriptions.findAllByActiveTrue()) {
            try {
                refresh(subscription.getUserId());
            } catch (CalendarSubscriptionRefreshException | ResourceNotFoundException ignored) {
                // One subscription must not prevent the remaining users from refreshing.
            }
        }
    }

    private CalendarSubscription replaceOrCreate(
            UUID userId, CalendarSubscriptionUrlCipher.EncryptedUrl encrypted, Instant now) {
        return subscriptions.findByUserId(userId)
                .map(subscription -> {
                    subscription.replaceUrl(encrypted.ciphertext(), encrypted.iv(), now);
                    return subscription;
                })
                .orElseGet(() -> new CalendarSubscription(
                        UUID.randomUUID(), userId, encrypted.ciphertext(), encrypted.iv(), now));
    }

    private String errorCode(RuntimeException exception) {
        if (exception instanceof CalendarSubscriptionFetchException fetchException) {
            return fetchException.getCode();
        }
        if (exception instanceof ImportTooLargeException) {
            return "IMPORT_TOO_LARGE";
        }
        if (exception instanceof InvalidCalendarException invalidCalendar) {
            return invalidCalendar.getCode();
        }
        if (exception instanceof ConcurrentImportException) {
            return "IMPORT_IN_PROGRESS";
        }
        return "REFRESH_FAILED";
    }
}
