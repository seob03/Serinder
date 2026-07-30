package com.serinder.ai;

import com.serinder.ecampus.rag.RagProperties;
import java.net.URI;
import java.util.List;
import java.util.UUID;
import org.springframework.ai.embedding.EmbeddingModel;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
public class RagRetrievalService {
    private static final int MAX_QUESTION_LENGTH = 1_000;
    private static final int MAX_RESULTS = 6;
    private static final double MINIMUM_SIMILARITY = 0.65;

    private final JdbcTemplate jdbc;
    private final ObjectProvider<EmbeddingModel> embeddingModels;
    private final RagProperties properties;

    public RagRetrievalService(
            JdbcTemplate jdbc,
            ObjectProvider<EmbeddingModel> embeddingModels,
            RagProperties properties) {
        this.jdbc = jdbc;
        this.embeddingModels = embeddingModels;
        this.properties = properties;
    }

    public List<RagSearchResult> search(UUID userId, String question) {
        if (userId == null) {
            throw new IllegalArgumentException("userId is required");
        }
        String normalizedQuestion = normalizeQuestion(question);
        if (!hasStoredChunks(userId)) {
            return List.of();
        }
        EmbeddingModel embeddingModel = embeddingModels.getIfAvailable();
        if (embeddingModel == null) {
            throw new IllegalStateException("RAG_EMBEDDING_MODEL_UNAVAILABLE");
        }
        String vector = vectorLiteral(embeddingModel.embed(normalizedQuestion));

        return jdbc.query("""
                select
                    c.id,
                    c.content,
                    d.course_name,
                    d.title,
                    d.source_url,
                    1 - (c.embedding <=> cast(? as vector)) as similarity
                from ecampus_document_chunks c
                join ecampus_documents d on d.id = c.document_id
                where c.user_id = ?
                  and d.user_id = ?
                  and 1 - (c.embedding <=> cast(? as vector)) >= ?
                order by c.embedding <=> cast(? as vector)
                limit ?
                """,
                (resultSet, rowNumber) -> new RagSearchResult(
                        resultSet.getLong("id"),
                        resultSet.getString("content"),
                        resultSet.getString("course_name"),
                        resultSet.getString("title"),
                        URI.create(resultSet.getString("source_url")),
                        resultSet.getDouble("similarity")),
                vector,
                userId,
                userId,
                vector,
                MINIMUM_SIMILARITY,
                vector,
                MAX_RESULTS);
    }

    private boolean hasStoredChunks(UUID userId) {
        Boolean exists = jdbc.queryForObject("""
                select exists (
                    select 1
                    from ecampus_document_chunks c
                    join ecampus_documents d on d.id = c.document_id
                    where c.user_id = ?
                      and d.user_id = ?
                )
                """, Boolean.class, userId, userId);
        return Boolean.TRUE.equals(exists);
    }

    private String normalizeQuestion(String question) {
        if (question == null || question.isBlank()) {
            throw new IllegalArgumentException("question must not be blank");
        }
        String normalized = question.strip();
        if (normalized.length() > MAX_QUESTION_LENGTH) {
            throw new IllegalArgumentException(
                    "question must not exceed " + MAX_QUESTION_LENGTH + " characters");
        }
        return normalized;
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
