package com.serinder.ecampus.rag;

import com.serinder.ecampus.EcampusHttpSession;
import com.serinder.ecampus.EcampusProperties;
import com.serinder.ecampus.rag.parser.AssignmentDocumentParser;
import com.serinder.ecampus.rag.parser.EcampusActivityLink;
import com.serinder.ecampus.rag.parser.EcampusCourseLink;
import com.serinder.ecampus.rag.parser.EcampusCourseParser;
import com.serinder.ecampus.rag.parser.EcampusDocumentParsingException;
import com.serinder.ecampus.rag.parser.OnlineLectureDocumentParser;
import com.serinder.ecampus.rag.parser.QuizDocumentParser;
import com.serinder.ecampus.rag.parser.UbboardDocumentParser;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

@Component
public final class EcampusContentCollector {
    private static final Logger log = LoggerFactory.getLogger(EcampusContentCollector.class);
    private static final String NOTICE_UNAVAILABLE = "NOTICE_UNAVAILABLE";
    private static final int MAX_LOG_TEXT_LENGTH = 160;
    private static final int MAX_COURSES = 100;
    private static final int MAX_ACTIVITIES = 1_000;

    private final EcampusProperties properties;
    private final EcampusCourseParser courseParser = new EcampusCourseParser();
    private final UbboardDocumentParser ubboardParser = new UbboardDocumentParser();
    private final AssignmentDocumentParser assignmentParser = new AssignmentDocumentParser();
    private final QuizDocumentParser quizParser = new QuizDocumentParser();
    private final OnlineLectureDocumentParser onlineLectureParser =
            new OnlineLectureDocumentParser();

    public EcampusContentCollector(EcampusProperties properties) {
        this.properties = properties;
        if (properties.maxHtmlResponseBytes() < 1) {
            throw new IllegalArgumentException(
                    "maxHtmlResponseBytes must be greater than zero");
        }
    }

    public ContentCollectionResult collect(EcampusHttpSession session) {
        String dashboard = fetchHtml(
                session, requireSameOrigin(properties.dashboardUrl()), "DASHBOARD_FETCH_FAILED");
        List<EcampusCourseLink> courses = courseParser.parseCourseLinks(
                dashboard, properties.dashboardUrl()).stream().limit(MAX_COURSES).toList();
        log.info(
                "ecampus-content stage=course-discovery result=success courses={}",
                courses.size());
        List<CollectedDocument> documents = new ArrayList<>();
        List<ContentCollectionFailure> failures = new ArrayList<>();
        Map<String, EcampusActivityLink> activities = new LinkedHashMap<>();

        for (EcampusCourseLink course : courses) {
            collectCourseActivities(session, course, activities, failures);
            if (activities.size() >= MAX_ACTIVITIES) {
                break;
            }
        }
        log.info(
                "ecampus-content stage=activity-discovery result=success activities={}",
                activities.size());

        for (EcampusActivityLink activity : activities.values()) {
            try {
                String html = fetchHtml(
                        session, requireSameOrigin(activity.sourceUrl()), "FETCH_FAILED");
                documents.add(parseDocument(html, activity));
            } catch (CollectionException exception) {
                failures.add(failure(activity, exception.reasonCode()));
                log.warn(
                        "ecampus-content stage=document-fetch result=failed "
                                + "sourceType={} externalId={} reason={}",
                        activity.sourceType(),
                        safeLogText(activity.externalId()),
                        exception.reasonCode());
            } catch (EcampusDocumentParsingException exception) {
                if (NOTICE_UNAVAILABLE.equals(exception.getReasonCode())) {
                    log.info(
                            "ecampus-content stage=document-parse result=skipped "
                                    + "sourceType={} externalId={} reason={}",
                            activity.sourceType(),
                            safeLogText(activity.externalId()),
                            exception.getReasonCode());
                    continue;
                }
                failures.add(failure(activity, exception.getReasonCode()));
                log.warn(
                        "ecampus-content stage=document-parse result=failed "
                                + "sourceType={} externalId={} reason={}",
                        activity.sourceType(),
                        safeLogText(activity.externalId()),
                        exception.getReasonCode());
            }
        }
        logCollectionSummary(documents, failures);
        return new ContentCollectionResult(documents, failures);
    }

    private void collectCourseActivities(
            EcampusHttpSession session,
            EcampusCourseLink course,
            Map<String, EcampusActivityLink> activities,
            List<ContentCollectionFailure> failures) {
        String courseHtml;
        try {
            courseHtml = fetchHtml(
                    session, requireSameOrigin(course.sourceUrl()), "COURSE_FETCH_FAILED");
        } catch (CollectionException exception) {
            log.warn(
                    "ecampus-content stage=course-fetch result=failed courseId={} reason={}",
                    safeLogText(course.externalCourseId()),
                    exception.reasonCode());
            return;
        }
        addActivities(
                activities,
                courseParser.parseActivityLinks(
                        courseHtml,
                        course.sourceUrl(),
                        course.externalCourseId(),
                        course.courseName()));

        for (URI boardUrl : courseParser.parseNoticeBoardLinks(
                courseHtml, course.sourceUrl())) {
            if (activities.size() >= MAX_ACTIVITIES) {
                return;
            }
            try {
                URI safeBoardUrl = requireSameOrigin(boardUrl);
                String boardHtml = fetchHtml(session, safeBoardUrl, "FETCH_FAILED");
                addActivities(
                        activities,
                        courseParser.parseActivityLinks(
                                boardHtml,
                                safeBoardUrl,
                                course.externalCourseId(),
                                course.courseName()));
            } catch (CollectionException exception) {
                failures.add(new ContentCollectionFailure(
                        EcampusSourceType.NOTICE,
                        "ubboard:list",
                        exception.reasonCode()));
                log.warn(
                        "ecampus-content stage=notice-board-fetch result=failed "
                                + "courseId={} reason={}",
                        safeLogText(course.externalCourseId()),
                        exception.reasonCode());
            }
        }
    }

    private void logCollectionSummary(
            List<CollectedDocument> documents,
            List<ContentCollectionFailure> failures) {
        boolean partial = !failures.isEmpty();
        log.atLevel(partial ? org.slf4j.event.Level.WARN : org.slf4j.event.Level.INFO)
                .log(
                        "ecampus-content stage=document-collection result={} "
                                + "documents={} failures={} notices={} assignments={} "
                                + "quizzes={} onlineLectures={}",
                        partial ? "partial" : "success",
                        documents.size(),
                        failures.size(),
                        countDocuments(documents, EcampusSourceType.NOTICE),
                        countDocuments(documents, EcampusSourceType.ASSIGNMENT),
                        countDocuments(documents, EcampusSourceType.QUIZ),
                        countDocuments(documents, EcampusSourceType.ONLINE_LECTURE));
    }

    private long countDocuments(
            List<CollectedDocument> documents, EcampusSourceType sourceType) {
        return documents.stream()
                .filter(document -> document.sourceType() == sourceType)
                .count();
    }

    private void addActivities(
            Map<String, EcampusActivityLink> target,
            List<EcampusActivityLink> discovered) {
        for (EcampusActivityLink activity : discovered) {
            if (target.size() >= MAX_ACTIVITIES) {
                return;
            }
            if (sameOrigin(activity.sourceUrl())) {
                target.putIfAbsent(activity.externalId(), activity);
            }
        }
    }

    private CollectedDocument parseDocument(
            String html, EcampusActivityLink activity) {
        return switch (activity.sourceType()) {
            case NOTICE -> ubboardParser.parse(html, activity);
            case ASSIGNMENT -> assignmentParser.parse(html, activity);
            case QUIZ -> quizParser.parse(html, activity);
            case ONLINE_LECTURE -> onlineLectureParser.parse(html, activity);
        };
    }

    private ContentCollectionFailure failure(
            EcampusActivityLink activity, String reasonCode) {
        return new ContentCollectionFailure(
                activity.sourceType(),
                activity.externalId(),
                reasonCode);
    }

    private String fetchHtml(
            EcampusHttpSession session, URI uri, String failureCode) {
        HttpRequest request = HttpRequest.newBuilder(uri)
                .timeout(properties.requestTimeout())
                .header("Accept", "text/html,application/xhtml+xml")
                .header("User-Agent", "Serinder-eCampus-Connector/1.0")
                .GET()
                .build();
        HttpResponse<InputStream> response =
                session.send(request, HttpResponse.BodyHandlers.ofInputStream());
        try (InputStream body = response.body()) {
            if (response.statusCode() < 200 || response.statusCode() >= 300) {
                throw new CollectionException(failureCode);
            }
            if (!sameOrigin(response.uri())) {
                throw new CollectionException("CROSS_ORIGIN_REDIRECT");
            }
            long contentLength = response.headers()
                    .firstValueAsLong("Content-Length")
                    .orElse(-1);
            if (contentLength > properties.maxHtmlResponseBytes()) {
                throw new CollectionException("RESPONSE_TOO_LARGE");
            }
            byte[] bytes = body.readNBytes(properties.maxHtmlResponseBytes() + 1);
            if (bytes.length > properties.maxHtmlResponseBytes()) {
                throw new CollectionException("RESPONSE_TOO_LARGE");
            }
            return new String(bytes, StandardCharsets.UTF_8);
        } catch (IOException exception) {
            throw new CollectionException("RESPONSE_READ_FAILED");
        }
    }

    private URI requireSameOrigin(URI uri) {
        if (!sameOrigin(uri)) {
            throw new CollectionException("CROSS_ORIGIN_URL");
        }
        return uri;
    }

    private boolean sameOrigin(URI uri) {
        URI origin = properties.dashboardUrl();
        return uri != null
                && origin.getScheme().equalsIgnoreCase(uri.getScheme())
                && origin.getHost().equalsIgnoreCase(uri.getHost())
                && effectivePort(origin) == effectivePort(uri)
                && uri.getUserInfo() == null;
    }

    private int effectivePort(URI uri) {
        if (uri.getPort() >= 0) {
            return uri.getPort();
        }
        return "https".equalsIgnoreCase(uri.getScheme()) ? 443 : 80;
    }

    private String safeLogText(String value) {
        if (value == null) {
            return "";
        }
        String normalized = value
                .replaceAll("[\\p{Cntrl}]+", " ")
                .replaceAll("\\s+", " ")
                .replace('"', '\'')
                .trim();
        if (normalized.length() <= MAX_LOG_TEXT_LENGTH) {
            return normalized;
        }
        return normalized.substring(0, MAX_LOG_TEXT_LENGTH - 3) + "...";
    }

    private static final class CollectionException extends RuntimeException {
        private final String reasonCode;

        private CollectionException(String reasonCode) {
            super(reasonCode);
            this.reasonCode = reasonCode;
        }

        private String reasonCode() {
            return reasonCode;
        }
    }
}
