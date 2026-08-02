package com.serinder.ecampus.rag;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import org.junit.jupiter.api.Test;

class DocumentChunkerTest {

    @Test
    void keepsShortNormalizedDocumentInOneChunk() {
        DocumentChunker chunker = chunker(100, 15);

        assertThat(chunker.chunk("첫째 줄\r\n\r\n\r\n둘째 줄   \n"))
                .containsExactly("첫째 줄\n\n둘째 줄");
    }

    @Test
    void prefersParagraphBoundaryAndKeepsConfiguredOverlap() {
        DocumentChunker chunker = chunker(20, 5);

        List<String> chunks = chunker.chunk("ABCDEFGHIJ\n\nKLMNOPQRSTUVWXYZ");

        assertThat(chunks.get(0)).isEqualTo("ABCDEFGHIJ");
        assertThat(chunks.get(1)).startsWith("FGHIJ");
        assertOverlap(chunks, 5);
    }

    @Test
    void splitsLongParagraphDeterministicallyWithoutLosingText() {
        DocumentChunker chunker = chunker(10, 3);
        String text = "abcdefghijklmnopqrstuvwxyz";

        List<String> chunks = chunker.chunk(text);

        assertThat(chunks).containsExactly(
                "abcdefghij",
                "hijklmnopq",
                "opqrstuvwx",
                "vwxyz");
        assertOverlap(chunks, 3);
        assertThat(reconstruct(chunks, 3)).isEqualTo(text);
        assertThat(chunks).allMatch(chunk -> !chunk.isBlank() && chunk.length() <= 10);
    }

    private DocumentChunker chunker(int size, int overlap) {
        return new DocumentChunker(new RagProperties(1536, size, overlap, 0.35));
    }

    private void assertOverlap(List<String> chunks, int overlap) {
        for (int index = 1; index < chunks.size(); index++) {
            String previous = chunks.get(index - 1);
            String current = chunks.get(index);
            assertThat(current.substring(0, Math.min(overlap, current.length())))
                    .isEqualTo(previous.substring(
                            previous.length() - Math.min(overlap, current.length())));
        }
    }

    private String reconstruct(List<String> chunks, int overlap) {
        StringBuilder result = new StringBuilder(chunks.get(0));
        for (int index = 1; index < chunks.size(); index++) {
            result.append(chunks.get(index).substring(
                    Math.min(overlap, chunks.get(index).length())));
        }
        return result.toString();
    }
}
