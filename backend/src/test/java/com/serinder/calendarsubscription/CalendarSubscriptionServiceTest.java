package com.serinder.calendarsubscription;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.serinder.calendarimport.CalendarImportService;
import com.serinder.calendarimport.CalendarImportLock;
import com.serinder.calendarimport.InvalidCalendarException;
import com.serinder.calendarimport.MissingEventPolicy;
import com.serinder.calendarimport.model.ImportResult;
import java.io.InputStream;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

@ExtendWith(MockitoExtension.class)
class CalendarSubscriptionServiceTest {
    private static final String ENCRYPTION_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=";
    private static final URI SUBSCRIPTION_URL = URI.create("https://calendar.example.test/feed.ics");
    private static final byte[] INITIAL_CALENDAR = "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"
            .getBytes(StandardCharsets.UTF_8);

    @Mock CalendarSubscriptionRepository subscriptions;
    @Mock CalendarSubscriptionUrlValidator validator;
    @Mock CalendarSubscriptionFetcher fetcher;
    @Mock CalendarImportService imports;
    @Mock CalendarImportLock lock;
    @Mock CalendarSubscriptionRefreshTransactionService refreshTransactions;

    private CalendarSubscriptionUrlCipher cipher;
    private CalendarSubscriptionService service;
    private UUID userId;

    @BeforeEach
    void setUp() {
        cipher = new CalendarSubscriptionUrlCipher(ENCRYPTION_KEY);
        service = new CalendarSubscriptionService(
                subscriptions, cipher, validator, fetcher, imports, lock, refreshTransactions);
        userId = UUID.randomUUID();
        when(validator.validate(SUBSCRIPTION_URL.toString())).thenReturn(SUBSCRIPTION_URL);
    }

    @Test
    void connectsAfterImportingInitialCalendarAndStoresTheUrlEncrypted() {
        ImportResult imported = new ImportResult(24, 20, 2, 0, 1, 1, List.of());
        when(imports.importCalendar(
                        eq(userId),
                        eq("ecampus-subscription.ics"),
                        any(InputStream.class),
                        eq(MissingEventPolicy.KEEP_MISSING)))
                .thenReturn(imported);
        when(subscriptions.findByUserId(userId)).thenReturn(Optional.empty());
        when(subscriptions.save(any(CalendarSubscription.class)))
                .thenAnswer(invocation -> invocation.getArgument(0));

        CalendarSubscriptionResponse response = service.connect(userId, SUBSCRIPTION_URL, INITIAL_CALENDAR);

        ArgumentCaptor<CalendarSubscription> savedSubscription =
                ArgumentCaptor.forClass(CalendarSubscription.class);
        verify(subscriptions).save(savedSubscription.capture());
        CalendarSubscription saved = savedSubscription.getValue();
        assertThat(response.configured()).isTrue();
        assertThat(response.processed()).isEqualTo(24);
        assertThat(new String(saved.getEncryptedUrl(), StandardCharsets.ISO_8859_1))
                .doesNotContain(SUBSCRIPTION_URL.toString());
        assertThat(cipher.decrypt(saved.getEncryptedUrl(), saved.getEncryptionIv()))
                .isEqualTo(SUBSCRIPTION_URL.toString());
    }

    @Test
    void preservesExistingEncryptedSubscriptionWhenInitialImportFails() {
        CalendarSubscriptionUrlCipher.EncryptedUrl encrypted =
                cipher.encrypt("https://previous.example.test/feed.ics");
        CalendarSubscription existing = new CalendarSubscription(
                UUID.randomUUID(), userId, encrypted.ciphertext(), encrypted.iv(), Instant.now());
        byte[] originalCiphertext = existing.getEncryptedUrl();
        byte[] originalIv = existing.getEncryptionIv();
        lenient().when(subscriptions.findByUserId(userId)).thenReturn(Optional.of(existing));
        when(imports.importCalendar(
                        eq(userId),
                        eq("ecampus-subscription.ics"),
                        any(InputStream.class),
                        eq(MissingEventPolicy.KEEP_MISSING)))
                .thenThrow(new InvalidCalendarException("INVALID_CALENDAR"));

        assertThatThrownBy(() -> service.connect(userId, SUBSCRIPTION_URL, INITIAL_CALENDAR))
                .isInstanceOf(InvalidCalendarException.class);

        assertThat(existing.getEncryptedUrl()).isEqualTo(originalCiphertext);
        assertThat(existing.getEncryptionIv()).isEqualTo(originalIv);
    }
}
