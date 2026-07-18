package com.serinder.calendarsubscription;

import java.net.URI;

interface CalendarSubscriptionFetcher {
    byte[] fetch(URI uri);
}
