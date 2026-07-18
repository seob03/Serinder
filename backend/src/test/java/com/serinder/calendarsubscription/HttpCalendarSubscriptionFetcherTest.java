package com.serinder.calendarsubscription;

import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.serinder.calendarimport.ImportTooLargeException;
import java.io.ByteArrayInputStream;
import org.junit.jupiter.api.Test;

class HttpCalendarSubscriptionFetcherTest {
    @Test
    void rejectsPayloadLargerThanCalendarImportLimit() {
        byte[] oversized = new byte[(5 * 1024 * 1024) + 1];

        assertThatThrownBy(() -> HttpCalendarSubscriptionFetcher.readBounded(
                new ByteArrayInputStream(oversized)))
                .isInstanceOf(ImportTooLargeException.class);
    }
}
