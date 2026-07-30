package com.serinder.ecampus.rag.parser;

import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;

import com.serinder.ecampus.rag.CollectedDocument;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;

public final class UbboardDocumentParser extends AbstractDocumentParser {
    private static final String PERMISSION_DENIED_MESSAGE =
            "게시물을 볼 수 있는 권한이 없습니다";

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
        String body = combinedText(page.select(".ubboard_view .content .text_to_html"));
        if (body.isBlank()) {
            throw new EcampusDocumentParsingException("NOTICE_BODY");
        }
        return collected(activity, title, body);
    }
}
