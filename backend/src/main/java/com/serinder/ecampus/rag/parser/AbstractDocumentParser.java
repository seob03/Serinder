package com.serinder.ecampus.rag.parser;

import com.serinder.ecampus.rag.CollectedDocument;
import com.serinder.ecampus.rag.EcampusSourceType;
import java.util.ArrayList;
import java.util.List;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.jsoup.safety.Safelist;
import org.jsoup.select.Elements;

abstract class AbstractDocumentParser {
    private static final String EXCLUDED = String.join(", ",
            "script",
            "style",
            "nav",
            "form",
            "button",
            "input",
            "select",
            "textarea",
            "video",
            "audio",
            "iframe",
            "[hidden]",
            "[aria-hidden=true]",
            ".hidden",
            ".accesshide",
            ".sr-only",
            ".attachments",
            ".filemanager",
            ".fp-repo-items",
            "a[download]",
            "a[href*=pluginfile]");

    protected CollectedDocument parseSingle(
            String html,
            EcampusActivityLink activity,
            String titleSelector,
            String bodySelector,
            String missingBodyCode) {
        Document page = Jsoup.parse(html, activity.sourceUrl().toString());
        String title = firstText(page, titleSelector);
        if (title.isBlank()) {
            title = activity.title();
        }
        String body = combinedText(page.select(bodySelector));
        if (body.isBlank()) {
            throw new EcampusDocumentParsingException(missingBodyCode);
        }
        return collected(activity, title, body);
    }

    protected CollectedDocument collected(
            EcampusActivityLink activity,
            String title,
            String body) {
        return new CollectedDocument(
                activity.sourceType(),
                activity.externalId(),
                activity.externalCourseId(),
                activity.courseName(),
                title,
                body,
                activity.sourceUrl(),
                activity.author(),
                activity.publishedAt());
    }

    protected String firstText(Document page, String selector) {
        for (Element element : page.select(selector)) {
            String text = cleanText(element);
            if (!text.isBlank()) {
                return text;
            }
        }
        return "";
    }

    protected String combinedText(Elements elements) {
        List<String> parts = new ArrayList<>();
        for (Element element : elements) {
            String text = cleanText(element);
            if (!text.isBlank() && parts.stream().noneMatch(text::equals)) {
                parts.add(text);
            }
        }
        return String.join("\n", parts);
    }

    protected String combinedSafeHtml(
            Elements elements,
            String baseUri,
            Safelist safelist) {
        List<String> parts = new ArrayList<>();
        Document.OutputSettings outputSettings = new Document.OutputSettings()
                .prettyPrint(false);
        for (Element element : elements) {
            Element copy = cleanCopy(element);
            String html = Jsoup.clean(copy.html(), baseUri, safelist, outputSettings).trim();
            if (!html.isBlank() && parts.stream().noneMatch(html::equals)) {
                parts.add(html);
            }
        }
        return String.join("\n", parts);
    }

    private String cleanText(Element element) {
        Element copy = cleanCopy(element);
        return copy.text().replaceAll("\\s+", " ").trim();
    }

    private Element cleanCopy(Element element) {
        Element copy = element.clone();
        copy.select(EXCLUDED).remove();
        return copy;
    }

    protected void requireType(
            EcampusActivityLink activity,
            EcampusSourceType expected) {
        if (activity.sourceType() != expected) {
            throw new IllegalArgumentException(
                    "parser expected " + expected + " but received " + activity.sourceType());
        }
    }
}
