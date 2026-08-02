package com.serinder.ecampus;

import com.serinder.calendarsubscription.CalendarSubscriptionResponse;
import com.serinder.calendarsubscription.CalendarSubscriptionService;
import java.util.UUID;
import org.springframework.stereotype.Service;

@Service
public class EcampusScheduleConnectionService {
    private final EcampusAuthenticator authenticator;
    private final EcampusCalendarExportClient calendarExport;
    private final CalendarSubscriptionService subscriptions;

    public EcampusScheduleConnectionService(
            EcampusAuthenticator authenticator,
            EcampusCalendarExportClient calendarExport,
            CalendarSubscriptionService subscriptions) {
        this.authenticator = authenticator;
        this.calendarExport = calendarExport;
        this.subscriptions = subscriptions;
    }

    public EcampusScheduleConnectionResponse connect(
            UUID userId, String studentId, String password) {
        try (EcampusHttpSession session = authenticator.authenticate(studentId, password)) {
            EcampusCalendarExport exported = calendarExport.download(session);
            CalendarSubscriptionResponse connected = subscriptions.connect(
                    userId, exported.subscriptionUrl(), exported.content());
            return new EcampusScheduleConnectionResponse(
                    connected.processed(), true, connected.lastRefreshedAt());
        }
    }
}
