package com.serinder.calendarsubscription;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

import java.lang.reflect.Method;
import org.junit.jupiter.api.Test;
import org.springframework.scheduling.annotation.Scheduled;

class CalendarSubscriptionSchedulerTest {
    @Test
    void scheduledJobRefreshesEveryActiveSubscriptionHourlyByDefault() throws Exception {
        CalendarSubscriptionService subscriptions = mock(CalendarSubscriptionService.class);
        CalendarSubscriptionScheduler scheduler = new CalendarSubscriptionScheduler(subscriptions);

        scheduler.refreshSubscriptions();

        verify(subscriptions).refreshAllActive();
        Method method = CalendarSubscriptionScheduler.class.getDeclaredMethod("refreshSubscriptions");
        assertThat(method.getAnnotation(Scheduled.class).fixedDelayString())
                .isEqualTo("${serinder.calendar-subscription.refresh-interval-ms:3600000}");
    }
}
