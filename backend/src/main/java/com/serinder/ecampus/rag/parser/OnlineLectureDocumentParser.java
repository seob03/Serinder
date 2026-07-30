package com.serinder.ecampus.rag.parser;

import static com.serinder.ecampus.rag.EcampusSourceType.ONLINE_LECTURE;

import com.serinder.ecampus.rag.CollectedDocument;

public final class OnlineLectureDocumentParser extends AbstractDocumentParser {

    public CollectedDocument parse(String html, EcampusActivityLink activity) {
        requireType(activity, ONLINE_LECTURE);
        return parseSingle(
                html,
                activity,
                ".page-header-headings h1, #page-header h1",
                "[role=main] .box.vod_info",
                "ONLINE_LECTURE_BODY");
    }
}
