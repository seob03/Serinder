package com.serinder.ecampus.rag;

public record ContentCollectionFailure(
        EcampusSourceType sourceType,
        String externalId,
        String reasonCode) {}
