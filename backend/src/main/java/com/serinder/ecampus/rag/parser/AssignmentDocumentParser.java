package com.serinder.ecampus.rag.parser;

import static com.serinder.ecampus.rag.EcampusSourceType.ASSIGNMENT;

import com.serinder.ecampus.rag.CollectedDocument;

public final class AssignmentDocumentParser extends AbstractDocumentParser {

    public CollectedDocument parse(String html, EcampusActivityLink activity) {
        requireType(activity, ASSIGNMENT);
        return parseSingle(
                html,
                activity,
                ".page-header-headings h1, #page-header h1",
                "[role=main] .activity-description, [role=main] .intro, #intro",
                "ASSIGNMENT_BODY");
    }
}
