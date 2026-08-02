package com.serinder.ecampus.rag.parser;

import static com.serinder.ecampus.rag.EcampusSourceType.ASSIGNMENT;
import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;
import static com.serinder.ecampus.rag.EcampusSourceType.ONLINE_LECTURE;
import static com.serinder.ecampus.rag.EcampusSourceType.QUIZ;

import com.serinder.ecampus.rag.EcampusSourceType;
import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;

public final class EcampusCourseParser {

    public List<EcampusCourseLink> parseCourseLinks(String html, URI pageUri) {
        Document page = Jsoup.parse(html, pageUri.toString());
        Map<String, EcampusCourseLink> courses = new LinkedHashMap<>();
        for (Element anchor : page.select("a[href*=/course/view.php]")) {
            URI sourceUrl = resolve(pageUri, anchor.attr("href"));
            if (!"/course/view.php".equals(sourceUrl.getPath())) {
                continue;
            }
            String courseId = query(sourceUrl).get("id");
            String courseName = linkText(anchor);
            if (hasText(courseId) && hasText(courseName)) {
                courses.putIfAbsent(courseId, new EcampusCourseLink(
                        courseId, courseName, sourceUrl));
            }
        }
        return List.copyOf(courses.values());
    }

    public List<URI> parseNoticeBoardLinks(String html, URI pageUri) {
        Document page = Jsoup.parse(html, pageUri.toString());
        Map<String, URI> boards = new LinkedHashMap<>();
        for (Element anchor : page.select(
                ".activity a[href*=/mod/ubboard/view.php]")) {
            URI sourceUrl = resolve(pageUri, anchor.attr("href"));
            String boardId = query(sourceUrl).get("id");
            if ("/mod/ubboard/view.php".equals(sourceUrl.getPath()) && hasText(boardId)) {
                boards.putIfAbsent(boardId, sourceUrl);
            }
        }
        return List.copyOf(boards.values());
    }

    public List<EcampusActivityLink> parseActivityLinks(
            String html,
            URI pageUri,
            String externalCourseId,
            String courseName) {
        Document page = Jsoup.parse(html, pageUri.toString());
        Map<String, EcampusActivityLink> activities = new LinkedHashMap<>();
        for (Element anchor : page.select("a[href]")) {
            URI sourceUrl = resolve(pageUri, anchor.attr("href"));
            ActivityIdentity identity = identity(sourceUrl);
            String title = linkText(anchor);
            if (identity == null
                    || !allowedOnPage(identity.sourceType(), pageUri)
                    || !hasText(title)) {
                continue;
            }
            activities.putIfAbsent(identity.externalId(), new EcampusActivityLink(
                    identity.sourceType(),
                    identity.externalId(),
                    externalCourseId,
                    courseName,
                    title,
                    sourceUrl,
                    pageUri));
        }
        return List.copyOf(activities.values());
    }

    private boolean allowedOnPage(EcampusSourceType sourceType, URI pageUri) {
        String pagePath = pageUri.getPath();
        if (sourceType == NOTICE) {
            return "/mod/ubboard/view.php".equals(pagePath);
        }
        return "/course/view.php".equals(pagePath);
    }

    private ActivityIdentity identity(URI sourceUrl) {
        Map<String, String> query = query(sourceUrl);
        String path = sourceUrl.getPath();
        String id = query.get("id");
        if ("/mod/ubboard/article.php".equals(path)
                && hasText(id)
                && hasText(query.get("bwid"))) {
            return new ActivityIdentity(
                    NOTICE,
                    "ubboard:article:" + id + ":" + query.get("bwid"));
        }
        if ("/mod/assign/view.php".equals(path) && hasText(id)) {
            return new ActivityIdentity(ASSIGNMENT, "assign:" + id);
        }
        if ("/mod/quiz/view.php".equals(path) && hasText(id)) {
            return new ActivityIdentity(QUIZ, "quiz:" + id);
        }
        if ("/mod/vod/view.php".equals(path) && hasText(id)) {
            return new ActivityIdentity(ONLINE_LECTURE, "vod:" + id);
        }
        return null;
    }

    private String linkText(Element anchor) {
        Element copy = anchor.clone();
        copy.select(".accesshide, .sr-only, [aria-hidden=true]").remove();
        Element named = copy.selectFirst(".instancename, .course-title");
        return normalize(named == null ? copy.text() : named.text());
    }

    private URI resolve(URI pageUri, String href) {
        return pageUri.resolve(href).normalize();
    }

    private Map<String, String> query(URI uri) {
        Map<String, String> values = new LinkedHashMap<>();
        if (uri.getRawQuery() == null) {
            return values;
        }
        for (String pair : uri.getRawQuery().split("&")) {
            String[] parts = pair.split("=", 2);
            String name = decode(parts[0]);
            String value = parts.length == 2 ? decode(parts[1]) : "";
            values.putIfAbsent(name, value);
        }
        return values;
    }

    private String decode(String value) {
        return URLDecoder.decode(value, StandardCharsets.UTF_8);
    }

    private String normalize(String value) {
        return value == null ? "" : value.replaceAll("\\s+", " ").trim();
    }

    private boolean hasText(String value) {
        return value != null && !value.isBlank();
    }

    private record ActivityIdentity(EcampusSourceType sourceType, String externalId) {}
}
