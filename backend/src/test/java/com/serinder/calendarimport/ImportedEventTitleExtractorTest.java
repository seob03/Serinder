package com.serinder.calendarimport;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

class ImportedEventTitleExtractorTest {
    private final ImportedEventTitleExtractor extractor =
            new ImportedEventTitleExtractor(
                    (systemInstruction, userPrompt) -> {
                        throw new AssertionError("title generation must not run in supports tests");
                    },
                    new ObjectMapper());

    @Test
    void supportsOnlyExactGenericDeadlineTitle() {
        assertThat(extractor.supports("마감 기한")).isTrue();
        assertThat(extractor.supports(" 마감 기한 ")).isFalse();
        assertThat(extractor.supports("마감 기한\n")).isFalse();
        assertThat(extractor.supports("Assignment NO 1 is due")).isFalse();
    }
}
