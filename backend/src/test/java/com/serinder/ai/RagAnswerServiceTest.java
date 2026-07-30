package com.serinder.ai;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.net.URI;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

@ExtendWith(MockitoExtension.class)
class RagAnswerServiceTest {
    @Mock RagRetrievalService retrieval;
    @Mock AiTextGenerator generator;

    private RagAnswerService answers;
    private UUID userId;

    @BeforeEach
    void setUp() {
        answers = new RagAnswerService(retrieval, generator);
        userId = UUID.randomUUID();
    }

    @Test
    void returnsFixedFallbackWithoutCallingChatWhenNothingWasRetrieved() {
        when(retrieval.search(userId, "없는 내용")).thenReturn(List.of());

        AiAnswer answer = answers.answer(userId, "없는 내용");

        assertThat(answer.answer()).isEqualTo(RagAnswerService.FALLBACK_ANSWER);
        assertThat(answer.sources()).isEmpty();
        verify(generator, never()).generate(
                org.mockito.ArgumentMatchers.anyString(),
                org.mockito.ArgumentMatchers.anyString());
    }

    @Test
    void suppliesNumberedGroundedContextAndBuildsSourcesOnTheServer() {
        URI originalUrl = URI.create(
                "https://ecampus.sejong.ac.kr/mod/assign/view.php?id=10");
        when(retrieval.search(userId, "과제 제출 형식이 뭐야?")).thenReturn(List.of(
                result(1, "PDF와 소스 코드를 제출합니다.", "운영체제", "과제 2", originalUrl),
                result(2, "마감은 금요일입니다.", "운영체제", "과제 2", originalUrl)));
        when(generator.generate(
                        org.mockito.ArgumentMatchers.anyString(),
                        org.mockito.ArgumentMatchers.anyString()))
                .thenReturn("PDF와 소스 코드를 함께 제출해야 해요. https://made-up.invalid");

        AiAnswer answer = answers.answer(userId, "과제 제출 형식이 뭐야?");

        ArgumentCaptor<String> system = ArgumentCaptor.forClass(String.class);
        ArgumentCaptor<String> user = ArgumentCaptor.forClass(String.class);
        verify(generator).generate(system.capture(), user.capture());
        assertThat(system.getValue())
                .contains("반드시 제공된 자료만")
                .contains("일정이나 Todo를 생성·수정·삭제했다고 말하지 마세요")
                .contains("출처 URL을 직접 만들지 마세요");
        assertThat(user.getValue())
                .contains("[자료 1]")
                .contains("강좌: 운영체제")
                .contains("제목: 과제 2")
                .contains("내용: PDF와 소스 코드를 제출합니다.")
                .contains("[자료 2]")
                .contains("[질문]\n과제 제출 형식이 뭐야?");
        assertThat(answer.sources()).containsExactly(
                new AiSource("운영체제", "과제 2", originalUrl));
        assertThat(answer.sources().getFirst().url().toString())
                .doesNotContain("made-up.invalid");
    }

    @Test
    void limitsContextAtChunkBoundaries() {
        List<RagSearchResult> results = List.of(
                result(1, "A".repeat(3_700), "강좌", "자료 1", url(1)),
                result(2, "B".repeat(3_700), "강좌", "자료 2", url(2)),
                result(3, "C".repeat(3_700), "강좌", "자료 3", url(3)));
        when(retrieval.search(userId, "긴 자료 질문")).thenReturn(results);
        when(generator.generate(
                        org.mockito.ArgumentMatchers.anyString(),
                        org.mockito.ArgumentMatchers.anyString()))
                .thenReturn("근거 있는 답");

        AiAnswer answer = answers.answer(userId, "긴 자료 질문");

        ArgumentCaptor<String> prompt = ArgumentCaptor.forClass(String.class);
        verify(generator).generate(
                org.mockito.ArgumentMatchers.anyString(), prompt.capture());
        assertThat(prompt.getValue())
                .contains("[자료 1]", "[자료 2]")
                .doesNotContain("[자료 3]")
                .hasSizeLessThanOrEqualTo(8_000);
        assertThat(answer.sources())
                .extracting(AiSource::title)
                .containsExactly("자료 1", "자료 2");
    }

    @Test
    void fallsBackSafelyForBlankOrFailedModelOutput() {
        when(retrieval.search(userId, "질문")).thenReturn(List.of(
                result(1, "본문", "강좌", "자료", url(1))));
        when(generator.generate(
                        org.mockito.ArgumentMatchers.anyString(),
                        org.mockito.ArgumentMatchers.anyString()))
                .thenReturn(" ");

        AiAnswer blank = answers.answer(userId, "질문");

        assertThat(blank).isEqualTo(
                new AiAnswer(RagAnswerService.FALLBACK_ANSWER, List.of()));

        when(generator.generate(
                        org.mockito.ArgumentMatchers.anyString(),
                        org.mockito.ArgumentMatchers.anyString()))
                .thenThrow(new IllegalStateException("model unavailable"));

        AiAnswer failed = answers.answer(userId, "질문");

        assertThat(failed).isEqualTo(
                new AiAnswer(RagAnswerService.FALLBACK_ANSWER, List.of()));
    }

    private RagSearchResult result(
            long id,
            String content,
            String course,
            String title,
            URI url) {
        return new RagSearchResult(id, content, course, title, url, 0.9);
    }

    private URI url(int id) {
        return URI.create(
                "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=" + id);
    }
}
