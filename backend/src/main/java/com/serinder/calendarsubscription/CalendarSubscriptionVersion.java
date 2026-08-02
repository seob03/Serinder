package com.serinder.calendarsubscription;

import java.util.Arrays;
import java.util.UUID;

record CalendarSubscriptionVersion(UUID id, byte[] encryptedUrl, byte[] encryptionIv) {
    CalendarSubscriptionVersion {
        encryptedUrl = encryptedUrl.clone();
        encryptionIv = encryptionIv.clone();
    }

    static CalendarSubscriptionVersion from(CalendarSubscription subscription) {
        return new CalendarSubscriptionVersion(
                subscription.getId(),
                subscription.getEncryptedUrl(),
                subscription.getEncryptionIv());
    }

    boolean matches(CalendarSubscription subscription) {
        return id.equals(subscription.getId())
                && Arrays.equals(encryptedUrl, subscription.getEncryptedUrl())
                && Arrays.equals(encryptionIv, subscription.getEncryptionIv());
    }
}
