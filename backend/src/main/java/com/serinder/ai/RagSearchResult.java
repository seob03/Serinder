package com.serinder.ai;

import java.net.URI;

public record RagSearchResult(
        long chunkId,
        String content,
        String courseName,
        String title,
        URI url,
        double similarity) {}
