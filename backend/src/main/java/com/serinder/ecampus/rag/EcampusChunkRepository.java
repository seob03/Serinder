package com.serinder.ecampus.rag;

import java.util.List;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class EcampusChunkRepository {
    private final JdbcTemplate jdbc;
    private final RagProperties properties;

    public EcampusChunkRepository(JdbcTemplate jdbc, RagProperties properties) {
        this.jdbc = jdbc;
        this.properties = properties;
    }

    public void deleteByDocumentId(long documentId) {
        jdbc.update(
                "delete from ecampus_document_chunks where document_id = ?",
                documentId);
    }

    public void insertAll(
            long documentId,
            UUID userId,
            List<String> chunks,
            List<float[]> embeddings) {
        if (chunks.size() != embeddings.size()) {
            throw new IllegalArgumentException(
                    "each chunk must have exactly one embedding");
        }
        for (int index = 0; index < chunks.size(); index++) {
            jdbc.update("""
                    insert into ecampus_document_chunks
                        (document_id, user_id, chunk_index, content, embedding)
                    values (?, ?, ?, ?, cast(? as vector))
                    """,
                    documentId,
                    userId,
                    index,
                    chunks.get(index),
                    vectorLiteral(embeddings.get(index)));
        }
    }

    private String vectorLiteral(float[] embedding) {
        if (embedding == null
                || embedding.length != properties.embeddingDimensions()) {
            throw new IllegalArgumentException(
                    "embedding dimensions do not match RAG configuration");
        }
        StringBuilder literal = new StringBuilder("[");
        for (int index = 0; index < embedding.length; index++) {
            float value = embedding[index];
            if (!Float.isFinite(value)) {
                throw new IllegalArgumentException(
                        "embedding values must be finite");
            }
            if (index > 0) {
                literal.append(',');
            }
            literal.append(Float.toString(value));
        }
        return literal.append(']').toString();
    }
}
