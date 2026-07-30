package com.serinder.ecampus.rag.parser;

import static com.serinder.ecampus.rag.EcampusSourceType.QUIZ;

import com.serinder.ecampus.rag.CollectedDocument;

public final class QuizDocumentParser extends AbstractDocumentParser {

    public CollectedDocument parse(String html, EcampusActivityLink activity) {
        requireType(activity, QUIZ);
        return parseSingle(
                html,
                activity,
                ".page-header-headings h1, #page-header h1",
                "[role=main] .quizinfo, [role=main] .activity-description, "
                        + "[role=main] .intro, #intro",
                "QUIZ_BODY");
    }
}
