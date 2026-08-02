package com.serinder.ecampus.rag;

import static com.serinder.ecampus.rag.EcampusSourceType.ASSIGNMENT;
import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;
import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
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
import org.springframework.context.annotation.Primary;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@SpringBootTest(properties = {
        "spring.jpa.hibernate.ddl-auto=validate",
        "spring.flyway.enabled=true",
        "spring.ai.model.embedding=none"
})
@Import(EcampusRagIndexerTest.EmbeddingTestConfiguration.class)
class EcampusRagIndexerTest {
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

    @Autowired EcampusRagIndexer indexer;
    @Autowired EcampusDocumentRepository documents;
    @Autowired JdbcTemplate jdbc;
    @Autowired FakeEmbeddingModel embeddings;

    private UUID userId;

    @BeforeEach
    void resetDatabase() {
        jdbc.update("delete from ecampus_document_chunks");
        jdbc.update("delete from ecampus_documents");
        jdbc.update("delete from users");
        userId = insertUser("rag-index@example.com");
        embeddings.reset();
    }

    @Test
    void indexesNewDocumentAndCarriesUserIdToEveryChunk() {
        IndexingResult result = indexer.index(
                userId, List.of(document(NOTICE, "article:1", "짧은 공지 본문")));

        EcampusDocument saved = documents.findByUserIdAndSourceTypeAndExternalId(
                userId, NOTICE, "article:1").orElseThrow();
        assertThat(result.indexedCount()).isEqualTo(1);
        assertThat(result.documentCount()).isEqualTo(1);
        assertThat(result.partial()).isFalse();
        assertThat(chunkCount(saved.getId())).isEqualTo(1);
        assertThat(jdbc.queryForList(
                "select distinct user_id from ecampus_document_chunks", UUID.class))
                .containsExactly(userId);
        assertThat(embeddings.calls()).isEqualTo(1);
    }

    @Test
    void embedsDocumentMetadataAlongsideChunkContent() {
        indexer.index(
                userId, List.of(document(NOTICE, "article:metadata", "검색할 본문")));

        assertThat(embeddings.inputs()).containsExactly("""
                자료 유형: NOTICE
                강좌: 테스트 과목
                제목: 테스트 제목 article:metadata
                내용:
                검색할 본문""");
    }

    @Test
    void unchangedDocumentDoesNotRequestEmbeddingAgain() {
        CollectedDocument document = document(NOTICE, "article:2", "같은 본문");
        indexer.index(userId, List.of(document));
        embeddings.reset();

        IndexingResult result = indexer.index(userId, List.of(document));

        assertThat(result.indexedCount()).isZero();
        assertThat(result.unchangedCount()).isEqualTo(1);
        assertThat(result.documentCount()).isEqualTo(1);
        assertThat(embeddings.calls()).isZero();
    }

    @Test
    void changedContentAtomicallyReplacesOldChunks() {
        String longBody = "가".repeat(1_600);
        indexer.index(userId, List.of(document(ASSIGNMENT, "assign:3", longBody)));
        EcampusDocument saved = documents.findByUserIdAndSourceTypeAndExternalId(
                userId, ASSIGNMENT, "assign:3").orElseThrow();
        List<Long> oldChunkIds = chunkIds(saved.getId());
        assertThat(oldChunkIds).hasSizeGreaterThan(1);
        embeddings.reset();

        IndexingResult result = indexer.index(
                userId, List.of(document(ASSIGNMENT, "assign:3", "변경된 짧은 본문")));

        assertThat(result.indexedCount()).isEqualTo(1);
        assertThat(chunkCount(saved.getId())).isEqualTo(1);
        assertThat(chunkIds(saved.getId())).doesNotContainAnyElementsOf(oldChunkIds);
        assertThat(embeddings.calls()).isEqualTo(1);
    }

    @Test
    void failedDocumentDoesNotRollbackSuccessfulDocumentOrDeleteOldData() {
        CollectedDocument old = document(NOTICE, "article:old", "기존 본문");
        indexer.index(userId, List.of(old));
        long oldChunkCount = chunkCount(documents.findByUserIdAndSourceTypeAndExternalId(
                userId, NOTICE, "article:old").orElseThrow().getId());
        embeddings.reset();

        IndexingResult result = indexer.index(userId, List.of(
                document(NOTICE, "article:good", "정상 본문"),
                document(NOTICE, "article:bad", "임베딩 실패"),
                document(NOTICE, "article:old", "임베딩 실패로 바뀐 본문")));

        assertThat(result.indexedCount()).isEqualTo(1);
        assertThat(result.failedCount()).isEqualTo(2);
        assertThat(result.partial()).isTrue();
        assertThat(documents.findByUserIdAndSourceTypeAndExternalId(
                userId, NOTICE, "article:good")).isPresent();
        assertThat(documents.findByUserIdAndSourceTypeAndExternalId(
                userId, NOTICE, "article:bad")).isEmpty();
        EcampusDocument preserved = documents.findByUserIdAndSourceTypeAndExternalId(
                userId, NOTICE, "article:old").orElseThrow();
        assertThat(preserved.getBody()).isEqualTo("기존 본문");
        assertThat(chunkCount(preserved.getId())).isEqualTo(oldChunkCount);
    }

    @Test
    void documentsMissingFromNextCollectionRemainStored() {
        indexer.index(userId, List.of(
                document(NOTICE, "article:keep", "보존 본문"),
                document(NOTICE, "article:new", "새 본문")));

        indexer.index(userId, List.of(document(NOTICE, "article:new", "새 본문")));

        assertThat(documents.findByUserIdAndSourceTypeAndExternalId(
                userId, NOTICE, "article:keep")).isPresent();
    }

    private CollectedDocument document(
            EcampusSourceType type, String externalId, String body) {
        return new CollectedDocument(
                type,
                externalId,
                "course:10",
                "테스트 과목",
                "테스트 제목 " + externalId,
                body,
                URI.create("https://ecampus.sejong.ac.kr/mod/assign/view.php?id=10"));
    }

    private long chunkCount(long documentId) {
        return jdbc.queryForObject(
                "select count(*) from ecampus_document_chunks where document_id = ?",
                Long.class,
                documentId);
    }

    private List<Long> chunkIds(long documentId) {
        return jdbc.queryForList(
                "select id from ecampus_document_chunks where document_id = ? order by id",
                Long.class,
                documentId);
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

    @TestConfiguration(proxyBeanMethods = false)
    static class EmbeddingTestConfiguration {
        @Bean
        @Primary
        FakeEmbeddingModel fakeEmbeddingModel() {
            return new FakeEmbeddingModel();
        }
    }

    static final class FakeEmbeddingModel implements EmbeddingModel {
        private static final int DIMENSIONS = 1_536;
        private final AtomicInteger calls = new AtomicInteger();
        private final List<String> inputs = new ArrayList<>();

        @Override
        public EmbeddingResponse call(EmbeddingRequest request) {
            List<Embedding> results = new ArrayList<>();
            for (int index = 0; index < request.getInstructions().size(); index++) {
                results.add(new Embedding(vector(request.getInstructions().get(index)), index));
            }
            return new EmbeddingResponse(results);
        }

        @Override
        public float[] embed(Document document) {
            return vector(document.getText());
        }

        @Override
        public int dimensions() {
            return DIMENSIONS;
        }

        int calls() {
            return calls.get();
        }

        void reset() {
            calls.set(0);
            inputs.clear();
        }

        List<String> inputs() {
            return List.copyOf(inputs);
        }

        private float[] vector(String content) {
            calls.incrementAndGet();
            inputs.add(content);
            if (content.contains("임베딩 실패")) {
                throw new IllegalStateException("synthetic embedding failure");
            }
            float[] vector = new float[DIMENSIONS];
            Arrays.fill(vector, (Math.abs(content.hashCode()) % 1_000) / 1_000f);
            return vector;
        }
    }
}
