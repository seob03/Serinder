package com.serinder.ai;

import java.util.List;

public record AiQuestionResponse(
        String answer, List<AiSource> sources) {

    public AiQuestionResponse {
        sources = List.copyOf(sources);
    }

    static AiQuestionResponse from(AiAnswer answer) {
        return new AiQuestionResponse(answer.answer(), answer.sources());
    }
}
