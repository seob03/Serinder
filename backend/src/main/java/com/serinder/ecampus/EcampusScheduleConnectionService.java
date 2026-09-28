package com.serinder.ecampus;

import com.serinder.calendarsubscription.CalendarSubscriptionResponse;
import com.serinder.calendarsubscription.CalendarSubscriptionService;
import com.serinder.ecampus.rag.EcampusContentCollector;
import com.serinder.ecampus.rag.EcampusCourseDiscoveryException;
import com.serinder.ecampus.rag.parser.EcampusCourseLink;
import com.serinder.ecampus.progress.EcampusLearningProgress;
import com.serinder.ecampus.progress.EcampusLearningProgressCollector;
import com.serinder.ecampus.progress.EcampusLearningProgressService;
import java.util.List;
import java.util.UUID;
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
    private final EcampusLearningProgressCollector learningProgressCollector;
    private final EcampusLearningProgressService learningProgress;

    public EcampusScheduleConnectionService(
            EcampusAuthenticator authenticator,
            EcampusCalendarExportClient calendarExport,
            EcampusContentCollector contentCollector,
            EcampusCourseCatalog courseCatalog,
            CalendarSubscriptionService subscriptions,
            EcampusLearningProgressCollector learningProgressCollector,
            EcampusLearningProgressService learningProgress) {
        this.authenticator = authenticator;
        this.calendarExport = calendarExport;
        this.contentCollector = contentCollector;
        this.courseCatalog = courseCatalog;
        this.subscriptions = subscriptions;
        this.learningProgressCollector = learningProgressCollector;
        this.learningProgress = learningProgress;
    }

    public EcampusScheduleConnectionResponse connect(
            UUID userId, String studentId, String password) {
        try (EcampusHttpSession session = authenticator.authenticate(studentId, password)) {
            EcampusCalendarExport exported = calendarExport.download(session);
            try {
                List<EcampusCourseLink> courses = contentCollector.discoverCourses(session);
                courseCatalog.remember(userId, courses);
            } catch (EcampusCourseDiscoveryException exception) {
                log.warn(
                        "ecampus-schedule stage=course-discovery result=fallback reason={}",
                        exception.getCode());
            }
            CalendarSubscriptionResponse connected = subscriptions.connect(
                    userId, exported.subscriptionUrl(), exported.content());
            boolean progressAvailable = false;
            int progressCourseCount = 0;
            try {
                List<EcampusLearningProgress> progress = learningProgressCollector.collect(session);
                learningProgress.replace(userId, progress);
                progressAvailable = true;
                progressCourseCount = progress.size();
            } catch (RuntimeException exception) {
                log.warn(
                        "ecampus-schedule stage=learning-progress result=fallback reason={}",
                        exception.getMessage());
            }
            return new EcampusScheduleConnectionResponse(
                    connected.processed(),
                    true,
                    connected.lastRefreshedAt(),
                    progressAvailable,
                    progressCourseCount);
        }
    }
}
