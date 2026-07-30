package com.serinder.ecampus.rag;

public record IndexingResult(
        int indexedCount,
        int unchangedCount,
        int failedCount) {

    public int documentCount() {
        return indexedCount + unchangedCount;
    }

    public boolean partial() {
        return failedCount > 0;
    }
}
