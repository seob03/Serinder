package com.serinder.ecampus.rag;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.springframework.ai.embedding.EmbeddingModel;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class EcampusDocumentIndexTransaction {
    public enum IndexOneResult { INDEXED, UNCHANGED }

    private final EcampusDocumentRepository documents;
    private final EcampusChunkRepository chunks;
    private final DocumentContentHasher hasher;
    private final DocumentChunker chunker;
    private final ObjectProvider<EmbeddingModel> embeddingModels;
    private final RagProperties properties;

    public EcampusDocumentIndexTransaction(
            EcampusDocumentRepository documents,
            EcampusChunkRepository chunks,
            DocumentContentHasher hasher,
            DocumentChunker chunker,
            ObjectProvider<EmbeddingModel> embeddingModels,
            RagProperties properties) {
        this.documents = documents;
        this.chunks = chunks;
        this.hasher = hasher;
        this.chunker = chunker;
        this.embeddingModels = embeddingModels;
        this.properties = properties;
    }

    @Transactional
    public IndexOneResult indexOne(UUID userId, CollectedDocument collected) {
        String contentHash = hasher.hash(collected);
        Instant now = Instant.now();
        EcampusDocument existing = documents
                .findByUserIdAndSourceTypeAndExternalId(
                        userId,
                        collected.sourceType(),
                        collected.externalId())
                .orElse(null);
        if (existing != null && existing.getContentHash().equals(contentHash)) {
            existing.observe(collected, contentHash, now);
            return IndexOneResult.UNCHANGED;
        }

        List<String> contentChunks = chunker.chunk(collected.body());
        if (contentChunks.isEmpty()) {
            throw new IllegalArgumentException("document body produced no chunks");
        }
        EmbeddingModel embeddingModel = embeddingModels.getIfAvailable();
        if (embeddingModel == null) {
            throw new IllegalStateException("RAG_EMBEDDING_MODEL_UNAVAILABLE");
        }
        List<float[]> vectors = embedAll(embeddingModel, collected, contentChunks);

        EcampusDocument document;
        if (existing == null) {
            document = new EcampusDocument(userId, collected, contentHash, now);
        } else {
            existing.observe(collected, contentHash, now);
            document = existing;
        }
        document = documents.saveAndFlush(document);
        chunks.deleteByDocumentId(document.getId());
        chunks.insertAll(document.getId(), userId, contentChunks, vectors);
        return IndexOneResult.INDEXED;
    }

    private List<float[]> embedAll(
            EmbeddingModel embeddingModel,
            CollectedDocument document,
            List<String> contentChunks) {
        List<float[]> vectors = new ArrayList<>(contentChunks.size());
        for (String content : contentChunks) {
            float[] vector = embeddingModel.embed(embeddingInput(document, content));
            validateEmbedding(vector);
            vectors.add(vector);
        }
        return vectors;
    }

    private String embeddingInput(CollectedDocument document, String content) {
        String courseName = document.courseName();
        if (courseName == null || courseName.isBlank()) {
            courseName = "강좌 정보 없음";
        }
        return """
                자료 유형: %s
                강좌: %s
                제목: %s
                내용:
                %s""".formatted(
                document.sourceType().name(),
                courseName.strip(),
                document.title().strip(),
                content);
    }

    private void validateEmbedding(float[] embedding) {
        if (embedding == null
                || embedding.length != properties.embeddingDimensions()) {
            throw new IllegalArgumentException(
                    "embedding dimensions do not match RAG configuration");
        }
        for (float value : embedding) {
            if (!Float.isFinite(value)) {
                throw new IllegalArgumentException(
                        "embedding values must be finite");
            }
        }
    }
}
