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
import java.net.URLDecoder;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

@Component
public final class EcampusContentCollector {
    private static final Logger log = LoggerFactory.getLogger(EcampusContentCollector.class);
    private static final String NOTICE_UNAVAILABLE = "NOTICE_UNAVAILABLE";
    private static final String BROWSER_USER_AGENT =
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    + "AppleWebKit/537.36 (KHTML, like Gecko) "
                    + "Chrome/151.0.0.0 Safari/537.36 "
                    + "Serinder-eCampus-Connector/1.0";
    private static final String ACCEPT_LANGUAGE = "ko,en-US;q=0.9,en;q=0.8";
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
            String html = null;
            try {
                html = fetchHtml(
                        session,
                        requireSameOrigin(activity.sourceUrl()),
                        "FETCH_FAILED",
                        requireSameOrigin(activity.referrerUrl()));
                documents.add(parseDocument(html, activity));
            } catch (CollectionException exception) {
                failures.add(failure(activity, exception.reasonCode()));
                log.warn(
                        "ecampus-content stage=document-fetch result=failed "
                                + "sourceType={} externalId={} courseId={} "
                                + "courseName='{}' title='{}' reason={}",
                        activity.sourceType(),
                        safeLogText(activity.externalId()),
                        safeLogText(activity.externalCourseId()),
                        safeLogText(activity.courseName()),
                        safeLogText(activity.title()),
                        exception.reasonCode());
            } catch (EcampusDocumentParsingException exception) {
                if (NOTICE_UNAVAILABLE.equals(exception.getReasonCode())) {
                    log.info(
                            "ecampus-content stage=document-parse result=skipped "
                                    + "sourceType={} externalId={} courseId={} "
                                    + "courseName='{}' title='{}' reason={}",
                            activity.sourceType(),
                            safeLogText(activity.externalId()),
                            safeLogText(activity.externalCourseId()),
                            safeLogText(activity.courseName()),
                            safeLogText(activity.title()),
                            exception.getReasonCode());
                    continue;
                }
                failures.add(failure(activity, exception.getReasonCode()));
                HtmlShape htmlShape = inspectHtmlShape(html);
                log.warn(
                        "ecampus-content stage=document-parse result=failed "
                                + "sourceType={} externalId={} courseId={} "
                                + "courseName='{}' title='{}' reason={} "
                                + "pageTitle='{}' ubboardViews={} subjectHeadings={} "
                                + "bodyNodes={}",
                        activity.sourceType(),
                        safeLogText(activity.externalId()),
                        safeLogText(activity.externalCourseId()),
                        safeLogText(activity.courseName()),
                        safeLogText(activity.title()),
                        exception.getReasonCode(),
                        safeLogText(htmlShape.pageTitle()),
                        htmlShape.ubboardViews(),
                        htmlShape.subjectHeadings(),
                        htmlShape.bodyNodes());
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
                    session,
                    requireSameOrigin(course.sourceUrl()),
                    "COURSE_FETCH_FAILED",
                    requireSameOrigin(properties.dashboardUrl()));
        } catch (CollectionException exception) {
            log.warn(
                    "ecampus-content stage=course-fetch result=failed courseId={} "
                            + "courseName='{}' reason={}",
                    safeLogText(course.externalCourseId()),
                    safeLogText(course.courseName()),
                    exception.reasonCode());
            return;
        }
        List<EcampusActivityLink> discoveredDirectActivities = courseParser.parseActivityLinks(
                courseHtml,
                course.sourceUrl(),
                course.externalCourseId(),
                course.courseName());
        int directActivities = addActivities(activities, discoveredDirectActivities);

        List<URI> noticeBoards = courseParser.parseNoticeBoardLinks(
                courseHtml, course.sourceUrl());
        int noticeArticles = 0;
        int boardFailures = 0;
        for (URI boardUrl : noticeBoards) {
            if (activities.size() >= MAX_ACTIVITIES) {
                break;
            }
            String boardId = queryParameter(boardUrl, "id");
            try {
                URI safeBoardUrl = requireSameOrigin(boardUrl);
                String boardHtml = fetchHtml(
                        session,
                        safeBoardUrl,
                        "FETCH_FAILED",
                        requireSameOrigin(course.sourceUrl()));
                List<EcampusActivityLink> boardActivities = courseParser.parseActivityLinks(
                        boardHtml,
                        safeBoardUrl,
                        course.externalCourseId(),
                        course.courseName());
                noticeArticles += addActivities(activities, boardActivities);
            } catch (CollectionException exception) {
                boardFailures++;
                failures.add(new ContentCollectionFailure(
                        EcampusSourceType.NOTICE,
                        "ubboard:list:" + safeLogText(boardId),
                        exception.reasonCode()));
                log.warn(
                        "ecampus-content stage=notice-board-fetch result=failed "
                                + "courseId={} courseName='{}' boardId={} reason={}",
                        safeLogText(course.externalCourseId()),
                        safeLogText(course.courseName()),
                        safeLogText(boardId),
                        exception.reasonCode());
            }
        }
        log.atLevel(boardFailures == 0
                        ? org.slf4j.event.Level.INFO
                        : org.slf4j.event.Level.WARN)
                .log(
                        "ecampus-content stage=course-activity-discovery result={} "
                                + "courseId={} courseName='{}' directActivities={} "
                                + "noticeBoards={} noticeArticles={}",
                        boardFailures == 0 ? "success" : "partial",
                        safeLogText(course.externalCourseId()),
                        safeLogText(course.courseName()),
                        directActivities,
                        noticeBoards.size(),
                        noticeArticles);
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

    private int addActivities(
            Map<String, EcampusActivityLink> target,
            List<EcampusActivityLink> discovered) {
        int added = 0;
        for (EcampusActivityLink activity : discovered) {
            if (target.size() >= MAX_ACTIVITIES) {
                return added;
            }
            if (sameOrigin(activity.sourceUrl())) {
                if (target.putIfAbsent(activity.externalId(), activity) == null) {
                    added++;
                }
            }
        }
        return added;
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
        return fetchHtml(session, uri, failureCode, null);
    }

    private String fetchHtml(
            EcampusHttpSession session,
            URI uri,
            String failureCode,
            URI referrer) {
        HttpRequest.Builder requestBuilder = HttpRequest.newBuilder(uri)
                .timeout(properties.requestTimeout())
                .header("Accept", "text/html,application/xhtml+xml")
                .header("Accept-Language", ACCEPT_LANGUAGE)
                .header("User-Agent", BROWSER_USER_AGENT);
        if (referrer != null) {
            requestBuilder.header("Referer", referrer.toString());
        }
        HttpRequest request = requestBuilder.GET().build();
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

    private String queryParameter(URI uri, String expectedName) {
        if (uri.getRawQuery() == null) {
            return "unknown";
        }
        for (String pair : uri.getRawQuery().split("&")) {
            String[] parts = pair.split("=", 2);
            String name = URLDecoder.decode(parts[0], StandardCharsets.UTF_8);
            if (expectedName.equals(name)) {
                return parts.length == 2
                        ? URLDecoder.decode(parts[1], StandardCharsets.UTF_8)
                        : "unknown";
            }
        }
        return "unknown";
    }

    private HtmlShape inspectHtmlShape(String html) {
        Document page = Jsoup.parse(html == null ? "" : html);
        return new HtmlShape(
                page.title(),
                page.select(".ubboard_view").size(),
                page.select(".ubboard_view .subject h3").size(),
                page.select(".ubboard_view .content .text_to_html").size());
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

    private record HtmlShape(
            String pageTitle,
            int ubboardViews,
            int subjectHeadings,
            int bodyNodes) {}
}
