package com.serinder.ecampus.rag.parser;

import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;

import com.serinder.ecampus.rag.CollectedDocument;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.jsoup.safety.Safelist;

public final class UbboardDocumentParser extends AbstractDocumentParser {
    private static final String PERMISSION_DENIED_MESSAGE =
            "게시물을 볼 수 있는 권한이 없습니다";
    private static final Pattern WRITTEN_AT = Pattern.compile(
            "(\\d{4}-\\d{2}-\\d{2}\\s+\\d{2}:\\d{2})");
    private static final DateTimeFormatter WRITTEN_AT_FORMAT =
            DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm");
    private static final ZoneId SEOUL = ZoneId.of("Asia/Seoul");
    private static final Safelist NOTICE_HTML = Safelist.relaxed()
            .addTags("h1", "h2", "h3", "h4", "h5", "h6", "hr", "pre", "code")
            .addAttributes("a", "target")
            .addEnforcedAttribute("a", "target", "_blank")
            .addEnforcedAttribute("a", "rel", "noopener noreferrer");

    public CollectedDocument parse(String html, EcampusActivityLink activity) {
        requireType(activity, NOTICE);
        Document page = Jsoup.parse(html, activity.sourceUrl().toString());
        if (page.text().contains(PERMISSION_DENIED_MESSAGE)) {
            throw new EcampusDocumentParsingException("NOTICE_UNAVAILABLE");
        }
        String title = firstText(page, ".ubboard_view .subject h3");
        if (title.isBlank()) {
            throw new EcampusDocumentParsingException("NOTICE_TITLE");
        }
        var bodyElements = page.select(".ubboard_view .content .text_to_html");
        String body = combinedText(bodyElements);
        if (body.isBlank()) {
            throw new EcampusDocumentParsingException("NOTICE_BODY");
        }
        String bodyHtml = combinedSafeHtml(
                bodyElements,
                activity.sourceUrl().toString(),
                NOTICE_HTML);
        return new CollectedDocument(
                activity.sourceType(),
                activity.externalId(),
                activity.externalCourseId(),
                activity.courseName(),
                title,
                body,
                bodyHtml,
                activity.sourceUrl(),
                author(page, activity.author()),
                publishedAt(page, activity.publishedAt()));
    }

    private String author(Document page, String fallback) {
        Element writer = page.selectFirst(".ubboard_view .info .writer");
        if (writer == null) {
            return fallback;
        }
        Element copy = writer.clone();
        copy.select(".title").remove();
        String value = copy.text().replaceFirst("^\\s*:\\s*", "").trim();
        return value.isBlank() ? fallback : value;
    }

    private Instant publishedAt(Document page, Instant fallback) {
        Element date = page.selectFirst(".ubboard_view .info .date");
        if (date == null) {
            return fallback;
        }
        Matcher matcher = WRITTEN_AT.matcher(date.text());
        if (!matcher.find()) {
            return fallback;
        }
        try {
            return LocalDateTime.parse(matcher.group(1), WRITTEN_AT_FORMAT)
                    .atZone(SEOUL)
                    .toInstant();
        } catch (DateTimeParseException exception) {
            return fallback;
        }
    }
}
