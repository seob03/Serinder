package com.serinder.ecampus.rag.parser;

import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;

import com.serinder.ecampus.rag.CollectedDocument;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;

public final class UbboardDocumentParser extends AbstractDocumentParser {

    public CollectedDocument parse(String html, EcampusActivityLink activity) {
        requireType(activity, NOTICE);
        Document page = Jsoup.parse(html, activity.sourceUrl().toString());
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
