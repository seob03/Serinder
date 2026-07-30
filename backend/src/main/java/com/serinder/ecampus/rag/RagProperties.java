package com.serinder.ecampus.rag;

import jakarta.validation.constraints.Min;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("serinder.rag")
public record RagProperties(
        @Min(1) int embeddingDimensions,
        @Min(1) int chunkSize,
        @Min(0) int chunkOverlap) {

    public RagProperties {
        if (chunkOverlap >= chunkSize) {
            throw new IllegalArgumentException(
                    "RAG chunk overlap must be smaller than chunk size");
        }
    }
}
