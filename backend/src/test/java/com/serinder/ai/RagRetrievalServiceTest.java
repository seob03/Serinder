package com.serinder.ai;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.ai.document.Document;
import org.springframework.ai.embedding.Embedding;
import org.springframework.ai.embedding.EmbeddingModel;
import org.springframework.ai.embedding.EmbeddingRequest;
import org.springframework.ai.embedding.EmbeddingResponse;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.context.annotation.Primary;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@SpringBootTest(properties = {
        "spring.jpa.hibernate.ddl-auto=validate",
        "spring.flyway.enabled=true",
        "spring.ai.model.embedding=none",
        "serinder.rag.minimum-similarity=0.35"
})
@Import(RagRetrievalServiceTest.EmbeddingTestConfiguration.class)
class RagRetrievalServiceTest {
    private static final int DIMENSIONS = 1_536;
    private static final PostgreSQLContainer<?> POSTGRES =
            new PostgreSQLContainer<>(DockerImageName.parse("pgvector/pgvector:pg17")
                    .asCompatibleSubstituteFor("postgres"));

    static {
        POSTGRES.start();
    }

    @DynamicPropertySource
    static void databaseProperties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
        registry.add("spring.datasource.username", POSTGRES::getUsername);
        registry.add("spring.datasource.password", POSTGRES::getPassword);
    }

    @Autowired RagRetrievalService retrieval;
    @Autowired JdbcTemplate jdbc;
    @Autowired FakeEmbeddingModel embeddings;

    private UUID currentUser;
    private UUID otherUser;

    @BeforeEach
    void resetDatabase() {
        jdbc.update("delete from ecampus_document_chunks");
        jdbc.update("delete from ecampus_documents");
        jdbc.update("delete from users");
        currentUser = insertUser("rag-search@example.com");
        otherUser = insertUser("other-rag-search@example.com");
        embeddings.use(unitVector(1.0));
    }

    @Test
    void searchesOnlyCurrentUsersChunksInDescendingSimilarityOrder() {
        insertChunk(currentUser, "mine-best", "운영체제", "과제 안내", 1.0);
        insertChunk(currentUser, "mine-second", "운영체제", "시험 안내", 0.4082);
        insertChunk(currentUser, "below-threshold", "운영체제", "무관한 글", 0.34);
        insertChunk(otherUser, "other-secret", "다른 강좌", "다른 사용자 글", 1.0);

        List<RagSearchResult> results = retrieval.search(currentUser, "제출 형식 알려줘");

        assertThat(results)
                .extracting(RagSearchResult::content)
                .containsExactly("mine-best", "mine-second")
                .doesNotContain("other-secret", "below-threshold");
        assertThat(results)
                .extracting(RagSearchResult::similarity)
                .isSortedAccordingTo((left, right) -> Double.compare(right, left));
        assertThat(results.get(0).courseName()).isEqualTo("운영체제");
        assertThat(results.get(0).title()).isEqualTo("과제 안내");
        assertThat(results.get(0).url().toString())
                .startsWith("https://ecampus.sejong.ac.kr/");
        assertThat(embeddings.calls()).isEqualTo(1);
    }

    @Test
    void returnsAtMostSixRows() {
        for (int index = 0; index < 8; index++) {
            insertChunk(
                    currentUser,
                    "chunk-" + index,
                    "강좌 " + index,
                    "자료 " + index,
                    0.99 - index * 0.03);
        }

        List<RagSearchResult> results = retrieval.search(currentUser, "질문");

        assertThat(results).hasSize(6);
        assertThat(results)
                .extracting(RagSearchResult::content)
                .containsExactly(
                        "chunk-0",
                        "chunk-1",
                        "chunk-2",
                        "chunk-3",
                        "chunk-4",
                        "chunk-5");
    }

    @Test
    void returnsEmptyWithoutEmbeddingWhenOnlyAnotherUserHasDocuments() {
        insertChunk(otherUser, "other-secret", "다른 강좌", "다른 사용자 글", 1.0);

        List<RagSearchResult> results = retrieval.search(currentUser, "질문");

        assertThat(results).isEmpty();
        assertThat(embeddings.calls()).isZero();
    }

    @Test
    void rejectsInvalidQuestionsAndEmbeddingDimensions() {
        assertThatThrownBy(() -> retrieval.search(currentUser, " "))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> retrieval.search(currentUser, "질문".repeat(501)))
                .isInstanceOf(IllegalArgumentException.class);

        insertChunk(currentUser, "본문", "강좌", "자료", 1.0);
        embeddings.use(new float[] {1.0f});

        assertThatThrownBy(() -> retrieval.search(currentUser, "정상 길이 질문"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("dimensions");
    }

    private long insertChunk(
            UUID userId,
            String content,
            String courseName,
            String title,
            double similarity) {
        Long documentId = jdbc.queryForObject("""
                insert into ecampus_documents
                    (user_id, external_course_id, course_name, source_type,
                     external_id, title, body, source_url, content_hash,
                     last_synced_at, created_at, updated_at)
                values (?, ?, ?, 'NOTICE', ?, ?, ?, ?, ?, now(), now(), now())
                returning id
                """,
                Long.class,
                userId,
                "course:" + title,
                courseName,
                "notice:" + UUID.randomUUID(),
                title,
                content,
                "https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id="
                        + Math.abs(content.hashCode()),
                "a".repeat(64));
        jdbc.update("""
                insert into ecampus_document_chunks
                    (document_id, user_id, chunk_index, content, embedding)
                values (?, ?, 0, ?, cast(? as vector))
                """,
                documentId,
                userId,
                content,
                vectorLiteral(unitVector(similarity)));
        return documentId;
    }

    private UUID insertUser(String email) {
        UUID id = UUID.randomUUID();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into users (id, email, password_hash, email_verified, created_at, updated_at)
                values (?, ?, ?, false, ?, ?)
                """, id, email, "hash", now, now);
        return id;
    }

    private static float[] unitVector(double cosine) {
        float[] vector = new float[DIMENSIONS];
        vector[0] = (float) cosine;
        vector[1] = (float) Math.sqrt(1.0 - cosine * cosine);
        return vector;
    }

    private String vectorLiteral(float[] vector) {
        StringBuilder literal = new StringBuilder("[");
        for (int index = 0; index < vector.length; index++) {
            if (index > 0) {
                literal.append(',');
            }
            literal.append(vector[index]);
        }
        return literal.append(']').toString();
    }

    @TestConfiguration(proxyBeanMethods = false)
    static class EmbeddingTestConfiguration {
        @Bean
        @Primary
        FakeEmbeddingModel fakeEmbeddingModel() {
            return new FakeEmbeddingModel();
        }
    }

    static final class FakeEmbeddingModel implements EmbeddingModel {
        private float[] vector = unitVector(1.0);
        private int calls;

        @Override
        public EmbeddingResponse call(EmbeddingRequest request) {
            List<Embedding> results = new ArrayList<>();
            for (int index = 0; index < request.getInstructions().size(); index++) {
                results.add(new Embedding(
                        embed(request.getInstructions().get(index)), index));
            }
            return new EmbeddingResponse(results);
        }

        @Override
        public float[] embed(Document document) {
            return embed(document.getText());
        }

        @Override
        public float[] embed(String text) {
            calls++;
            return Arrays.copyOf(vector, vector.length);
        }

        @Override
        public int dimensions() {
            return vector.length;
        }

        void use(float[] nextVector) {
            vector = Arrays.copyOf(nextVector, nextVector.length);
            calls = 0;
        }

        int calls() {
            return calls;
        }
    }
}
