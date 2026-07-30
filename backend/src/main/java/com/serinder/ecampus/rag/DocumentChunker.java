package com.serinder.ecampus.rag;

import java.util.ArrayList;
import java.util.List;
import org.springframework.stereotype.Component;

@Component
public final class DocumentChunker {
    private final int chunkSize;
    private final int chunkOverlap;

    public DocumentChunker(RagProperties properties) {
        this.chunkSize = properties.chunkSize();
        this.chunkOverlap = properties.chunkOverlap();
    }

    public List<String> chunk(String content) {
        String normalized = normalize(content);
        if (normalized.isBlank()) {
            return List.of();
        }
        List<String> chunks = new ArrayList<>();
        int start = 0;
        while (start < normalized.length()) {
            int end = Math.min(start + chunkSize, normalized.length());
            if (end < normalized.length()) {
                int paragraphBoundary = normalized.lastIndexOf("\n\n", end);
                int minimumUsefulBoundary = start + Math.max(chunkOverlap + 1, chunkSize / 2);
                if (paragraphBoundary >= minimumUsefulBoundary) {
                    end = paragraphBoundary;
                }
            }
            String chunk = normalized.substring(start, end);
            if (!chunk.isBlank()) {
                chunks.add(chunk);
            }
            if (end == normalized.length()) {
                break;
            }
            int nextStart = end - chunkOverlap;
            if (nextStart <= start) {
                nextStart = start + 1;
            }
            start = nextStart;
        }
        return List.copyOf(chunks);
    }

    private String normalize(String content) {
        if (content == null) {
            return "";
        }
        String lineNormalized = content.replace("\r\n", "\n").replace('\r', '\n');
        String[] lines = lineNormalized.split("\n", -1);
        for (int index = 0; index < lines.length; index++) {
            lines[index] = lines[index].stripTrailing();
        }
        return String.join("\n", lines)
                .replaceAll("\\n(?:[ \\t]*\\n){2,}", "\n\n")
                .strip();
    }
}
