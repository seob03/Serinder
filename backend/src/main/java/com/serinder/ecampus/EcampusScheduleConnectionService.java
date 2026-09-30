package com.serinder.ecampus;

import com.serinder.calendarsubscription.CalendarSubscriptionResponse;
import com.serinder.calendarsubscription.CalendarSubscriptionService;
import com.serinder.ecampus.rag.EcampusContentCollector;
import com.serinder.ecampus.rag.EcampusCourseDiscoveryException;
import com.serinder.ecampus.rag.parser.EcampusCourseLink;
import java.util.List;
import java.util.UUID;
import java.util.function.Consumer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

@Service
public class EcampusScheduleConnectionService {
    private static final Logger log = LoggerFactory.getLogger(
            EcampusScheduleConnectionService.class);
    private final EcampusAuthenticator authenticator;
    private final EcampusCalendarExportClient calendarExport;
    private final EcampusContentCollector contentCollector;
    private final EcampusCourseCatalog courseCatalog;
    private final CalendarSubscriptionService subscriptions;

    public EcampusScheduleConnectionService(
            EcampusAuthenticator authenticator,
            EcampusCalendarExportClient calendarExport,
            EcampusContentCollector contentCollector,
            EcampusCourseCatalog courseCatalog,
            CalendarSubscriptionService subscriptions) {
        this.authenticator = authenticator;
        this.calendarExport = calendarExport;
        this.contentCollector = contentCollector;
        this.courseCatalog = courseCatalog;
        this.subscriptions = subscriptions;
    }

    public EcampusScheduleConnectionResponse connect(
            UUID userId, String studentId, String password) {
        return connect(userId, studentId, password, ignored -> {});
    }

    public EcampusScheduleConnectionResponse connect(
            UUID userId,
            String studentId,
            String password,
            Consumer<EcampusSyncStep> progress) {
        progress.accept(EcampusSyncStep.AUTHENTICATING);
        try (EcampusHttpSession session = authenticator.authenticate(studentId, password)) {
            progress.accept(EcampusSyncStep.FETCHING_CALENDAR);
            EcampusCalendarExport exported = calendarExport.download(session);
            progress.accept(EcampusSyncStep.DISCOVERING_COURSES);
            try {
                List<EcampusCourseLink> courses = contentCollector.discoverCourses(session);
                courseCatalog.remember(userId, courses);
            } catch (EcampusCourseDiscoveryException exception) {
                log.warn(
                        "ecampus-schedule stage=course-discovery result=fallback reason={}",
                        exception.getCode());
            }
            progress.accept(EcampusSyncStep.IMPORTING_SCHEDULES);
            CalendarSubscriptionResponse connected = subscriptions.connect(
                    userId, exported.subscriptionUrl(), exported.content());
            return new EcampusScheduleConnectionResponse(
                    connected.processed(), true, connected.lastRefreshedAt());
        }
    }
}
