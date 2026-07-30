package com.serinder.ai;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.stereotype.Service;

@Service
public class RagAnswerService {
    public static final String FALLBACK_ANSWER =
            "저장된 자료에서 답을 찾지 못했어요.";

    private static final int MAX_CONTEXT_CHARS = 8_000;
    private static final String SYSTEM_INSTRUCTION = """
            당신은 Serinder의 읽기 전용 학업 자료 도우미입니다.
            반드시 제공된 자료만 사용해 한국어로 답하세요.
            자료에 없는 사실을 추측하지 마세요.
            일정이나 Todo를 생성·수정·삭제했다고 말하지 마세요.
            근거가 부족하면 "저장된 자료에서 답을 찾지 못했어요."라고 답하세요.
            출처 URL을 직접 만들지 마세요.
            """;

    private final RagRetrievalService retrieval;
    private final AiTextGenerator generator;

    public RagAnswerService(
            RagRetrievalService retrieval, AiTextGenerator generator) {
        this.retrieval = retrieval;
        this.generator = generator;
    }

    public AiAnswer answer(UUID userId, String question) {
        List<RagSearchResult> retrieved = retrieval.search(userId, question);
        PromptContext context = buildContext(retrieved, question);
        if (context.results().isEmpty()) {
            return fallback();
        }

        String generated;
        try {
            generated = generator.generate(SYSTEM_INSTRUCTION, context.prompt());
        } catch (RuntimeException exception) {
            return fallback();
        }
        if (generated == null || generated.isBlank()) {
            return fallback();
        }
        String answer = generated.strip();
        if (FALLBACK_ANSWER.equals(answer)) {
            return fallback();
        }
        return new AiAnswer(answer, sources(context.results()));
    }

    private PromptContext buildContext(
            List<RagSearchResult> results, String question) {
        String questionSection = "\n[질문]\n" + question.strip();
        StringBuilder prompt = new StringBuilder();
        List<RagSearchResult> included = new ArrayList<>();
        int number = 1;
        for (RagSearchResult result : results.stream().limit(6).toList()) {
            String block = """

                    [자료 %d]
                    강좌: %s
                    제목: %s
                    내용: %s
                    """.formatted(
                    number,
                    nullableText(result.courseName()),
                    result.title(),
                    result.content());
            if (prompt.length() + block.length() + questionSection.length()
                    > MAX_CONTEXT_CHARS) {
                break;
            }
            prompt.append(block);
            included.add(result);
            number++;
        }
        if (included.isEmpty()) {
            return new PromptContext("", List.of());
        }
        prompt.append(questionSection);
        return new PromptContext(prompt.toString().strip(), included);
    }

    private List<AiSource> sources(List<RagSearchResult> results) {
        Map<SourceKey, AiSource> unique = new LinkedHashMap<>();
        for (RagSearchResult result : results) {
            SourceKey key =
                    new SourceKey(result.courseName(), result.title(), result.url().toString());
            unique.putIfAbsent(
                    key,
                    new AiSource(result.courseName(), result.title(), result.url()));
        }
        return List.copyOf(unique.values());
    }

    private AiAnswer fallback() {
        return new AiAnswer(FALLBACK_ANSWER, List.of());
    }

    private String nullableText(String value) {
        return value == null || value.isBlank() ? "강좌 정보 없음" : value;
    }

    private record PromptContext(
            String prompt, List<RagSearchResult> results) {
        private PromptContext {
            results = List.copyOf(results);
        }
    }

    private record SourceKey(
            String courseName, String title, String url) {}
}
