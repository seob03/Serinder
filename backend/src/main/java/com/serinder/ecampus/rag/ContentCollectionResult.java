package com.serinder.ecampus.rag;

import java.util.List;

public record ContentCollectionResult(
        List<CollectedDocument> documents,
        List<ContentCollectionFailure> failures) {

    public ContentCollectionResult {
        documents = List.copyOf(documents);
        failures = List.copyOf(failures);
    }
}
