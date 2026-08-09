package com.serinder.ecampus.rag;

import static com.serinder.ecampus.rag.EcampusSourceType.NOTICE;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.net.URI;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.boot.test.autoconfigure.orm.jpa.DataJpaTest;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@DataJpaTest(properties = {
        "spring.jpa.hibernate.ddl-auto=validate",
        "spring.flyway.enabled=true"
})
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
class EcampusDocumentRepositoryTest {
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

    @Autowired EcampusDocumentRepository repository;
    @Autowired JdbcTemplate jdbc;

    private UUID userA;
    private UUID userB;

    @BeforeEach
    void createUsers() {
        userA = insertUser("rag-a@example.com");
        userB = insertUser("rag-b@example.com");
    }

    @Test
    void sameExternalIdIsIsolatedByUser() {
        EcampusDocument documentA = repository.saveAndFlush(
                document(userA, "article:100", "공지 A", hash('a')));

        assertThat(repository.findByUserIdAndSourceTypeAndExternalId(
                userA, NOTICE, "article:100")).contains(documentA);
        assertThat(repository.findByUserIdAndSourceTypeAndExternalId(
                userB, NOTICE, "article:100")).isEmpty();
        assertThatCode(() -> repository.saveAndFlush(
                document(userB, "article:100", "공지 B", hash('b'))))
                .doesNotThrowAnyException();
        assertThatThrownBy(() -> repository.saveAndFlush(
                document(userA, "article:100", "중복 공지", hash('c'))))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void deletingUserCascadesToDocuments() {
        repository.saveAndFlush(document(userA, "article:200", "삭제될 공지", hash('d')));

        jdbc.update("delete from users where id = ?", userA);

        assertThat(repository.findAll()).isEmpty();
    }

    @Test
    void persistsNoticePresentationMetadata() {
        Instant publishedAt = Instant.parse("2026-04-07T08:18:00Z");
        CollectedDocument collected = new CollectedDocument(
                NOTICE,
                "article:metadata",
                "course:10",
                "컴퓨터구조",
                "공지 제목",
                "공지 본문",
                "<p><strong>공지</strong> 본문</p>",
                URI.create("https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=10&bwid=20"),
                "테스트 교수",
                publishedAt);

        EcampusDocument saved = repository.saveAndFlush(new EcampusDocument(
                userA,
                collected,
                hash('9'),
                Instant.parse("2026-08-09T00:00:00Z")));

        assertThat(saved.getAuthor()).isEqualTo("테스트 교수");
        assertThat(saved.getPublishedAt()).isEqualTo(publishedAt);
        assertThat(saved.getBodyHtml()).isEqualTo("<p><strong>공지</strong> 본문</p>");
    }

    @Test
    void observingUnchangedContentOnlyAdvancesSyncTime() {
        Instant firstSync = Instant.parse("2026-07-30T01:00:00Z");
        Instant secondSync = Instant.parse("2026-07-30T02:00:00Z");
        EcampusDocument saved = repository.saveAndFlush(new EcampusDocument(
                userA,
                collected("article:300", "기존 제목", "기존 본문"),
                hash('e'),
                firstSync));

        boolean changed = saved.observe(
                collected("article:300", "무시할 제목", "무시할 본문"),
                hash('e'),
                secondSync);
        repository.saveAndFlush(saved);

        EcampusDocument reloaded = repository.findById(saved.getId()).orElseThrow();
        assertThat(changed).isFalse();
        assertThat(reloaded.getTitle()).isEqualTo("기존 제목");
        assertThat(reloaded.getBody()).isEqualTo("기존 본문");
        assertThat(reloaded.getLastSyncedAt()).isEqualTo(secondSync);
        assertThat(reloaded.getUpdatedAt()).isEqualTo(firstSync);
    }

    @Test
    void observingChangedContentUpdatesDocument() {
        Instant firstSync = Instant.parse("2026-07-30T01:00:00Z");
        Instant secondSync = Instant.parse("2026-07-30T02:00:00Z");
        EcampusDocument saved = repository.saveAndFlush(new EcampusDocument(
                userA,
                collected("article:400", "기존 제목", "기존 본문"),
                hash('f'),
                firstSync));

        boolean changed = saved.observe(
                collected("article:400", "변경된 제목", "변경된 본문"),
                hash('0'),
                secondSync);
        repository.saveAndFlush(saved);

        assertThat(changed).isTrue();
        assertThat(saved.getTitle()).isEqualTo("변경된 제목");
        assertThat(saved.getBody()).isEqualTo("변경된 본문");
        assertThat(saved.getContentHash()).isEqualTo(hash('0'));
        assertThat(saved.getLastSyncedAt()).isEqualTo(secondSync);
        assertThat(saved.getUpdatedAt()).isEqualTo(secondSync);
    }

    private EcampusDocument document(
            UUID userId, String externalId, String title, String hash) {
        Instant now = Instant.parse("2026-07-30T00:00:00Z");
        return new EcampusDocument(
                userId,
                collected(externalId, title, "본문"),
                hash,
                now);
    }

    private CollectedDocument collected(String externalId, String title, String body) {
        return new CollectedDocument(
                NOTICE,
                externalId,
                "course:10",
                "컴퓨터구조",
                title,
                body,
                URI.create("https://ecampus.sejong.ac.kr/mod/ubboard/article.php?id=10&bwid=20"));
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

    private String hash(char value) {
        return String.valueOf(value).repeat(64);
    }
}
