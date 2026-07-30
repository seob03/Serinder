package com.serinder.ai;

import java.util.List;
import java.util.Objects;

public record AiAnswer(String answer, List<AiSource> sources) {
    public AiAnswer {
        answer = Objects.requireNonNull(answer, "answer");
        sources = List.copyOf(sources);
    }
}
