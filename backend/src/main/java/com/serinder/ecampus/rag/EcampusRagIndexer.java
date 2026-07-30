package com.serinder.ecampus.rag;

import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;

@Service
public class EcampusRagIndexer {
    private final EcampusDocumentIndexTransaction transactions;

    public EcampusRagIndexer(EcampusDocumentIndexTransaction transactions) {
        this.transactions = transactions;
    }

    public IndexingResult index(
            UUID userId, List<CollectedDocument> collectedDocuments) {
        int indexed = 0;
        int unchanged = 0;
        int failed = 0;
        for (CollectedDocument document : collectedDocuments) {
            try {
                EcampusDocumentIndexTransaction.IndexOneResult result =
                        transactions.indexOne(userId, document);
                if (result == EcampusDocumentIndexTransaction.IndexOneResult.INDEXED) {
                    indexed++;
                } else {
                    unchanged++;
                }
            } catch (RuntimeException exception) {
                failed++;
            }
        }
        return new IndexingResult(indexed, unchanged, failed);
    }
}
