package com.serinder.ecampus.rag.parser;

import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;

import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.jsoup.select.Elements;

public final class EcampusNoticeListParser {
    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private static final Pattern PAGE_SUMMARY = Pattern.compile(
            "전체\\s*페이지\\s*:\\s*(\\d+)\\s*/\\s*(\\d+)");

    public EcampusNoticeListPage parse(String html, URI pageUri) {
        Document page = Jsoup.parse(html, pageUri.toString());
        Map<String, String> courseIds = courseIdsByName(page);
        List<EcampusActivityLink> notices = new ArrayList<>();
        for (Element row : page.select("table.ubboard_table tr")) {
            Elements cells = row.select("td");
            Element anchor = row.selectFirst("a[href*=/mod/ubboard/article.php]");
            Element course = anchor == null ? null : anchor.selectFirst("strong");
            if (cells.size() < 4 || anchor == null || course == null) {
                continue;
            }
            String courseName = unwrapCourseName(course.text());
            String courseId = courseIds.get(normalize(courseName));
            if (courseId == null) {
                continue;
            }
            URI sourceUrl = pageUri.resolve(anchor.attr("href")).normalize();
            Map<String, String> query = query(sourceUrl);
            String id = query.get("id");
            String bwid = query.get("bwid");
            String title = noticeTitle(anchor);
            if (!hasText(id) || !hasText(bwid) || !hasText(title)) {
                continue;
            }
            notices.add(new EcampusActivityLink(
                    NOTICE,
                    "ubboard:article:" + id + ":" + bwid,
                    courseId,
                    courseName,
                    title,
                    sourceUrl,
                    pageUri,
                    normalize(cells.get(2).text()),
                    parsePublishedDate(cells.get(3).text())));
        }
        int[] pages = pages(page.text());
        return new EcampusNoticeListPage(notices, pages[0], pages[1]);
    }

    private Map<String, String> courseIdsByName(Document page) {
        Map<String, String> result = new LinkedHashMap<>();
        for (Element option : page.select("select[name=mc] option[value]")) {
            String courseId = normalize(option.attr("value"));
            String courseName = normalize(option.text());
            if (hasText(courseId) && hasText(courseName)) {
                result.putIfAbsent(courseName, courseId);
            }
        }
        return result;
    }

    private String noticeTitle(Element anchor) {
        Element copy = anchor.clone();
        Element copiedCourse = copy.selectFirst("strong");
        if (copiedCourse != null) {
            copiedCourse.remove();
        }
        return normalize(copy.text());
    }

    private String unwrapCourseName(String value) {
        String normalized = normalize(value);
        if (normalized.length() >= 2
                && normalized.startsWith("[")
                && normalized.endsWith("]")) {
            return normalize(normalized.substring(1, normalized.length() - 1));
        }
        return normalized;
    }

    private Instant parsePublishedDate(String value) {
        try {
            return LocalDate.parse(normalize(value)).atStartOfDay(SEOUL).toInstant();
        } catch (DateTimeParseException exception) {
            return null;
        }
    }

    private int[] pages(String pageText) {
        Matcher matcher = PAGE_SUMMARY.matcher(pageText);
        if (!matcher.find()) {
            return new int[] {1, 1};
        }
        int current = Integer.parseInt(matcher.group(1));
        int total = Integer.parseInt(matcher.group(2));
        if (current < 1 || total < current) {
            return new int[] {1, 1};
        }
        return new int[] {current, total};
    }

    private Map<String, String> query(URI uri) {
        Map<String, String> values = new LinkedHashMap<>();
        if (uri.getRawQuery() == null) {
            return values;
        }
        for (String pair : uri.getRawQuery().split("&")) {
            String[] parts = pair.split("=", 2);
            String name = URLDecoder.decode(parts[0], StandardCharsets.UTF_8);
            String value = parts.length == 2
                    ? URLDecoder.decode(parts[1], StandardCharsets.UTF_8)
                    : "";
            values.putIfAbsent(name, value);
        }
        return values;
    }

    private String normalize(String value) {
        return value == null ? "" : value.replaceAll("\\s+", " ").trim();
    }

    private boolean hasText(String value) {
        return value != null && !value.isBlank();
    }
}
