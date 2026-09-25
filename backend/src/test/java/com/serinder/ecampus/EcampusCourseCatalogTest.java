package com.serinder.ecampus;

import static org.assertj.core.api.Assertions.assertThat;

import com.serinder.ecampus.rag.parser.EcampusCourseLink;
import java.net.URI;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.boot.test.autoconfigure.orm.jpa.DataJpaTest;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@DataJpaTest(properties = {
        "spring.jpa.hibernate.ddl-auto=validate",
        "spring.flyway.enabled=true"
})
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import(EcampusCourseCatalog.class)
class EcampusCourseCatalogTest {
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

    @Autowired EcampusCourseCatalog catalog;
    @Autowired EcampusCourseMappingRepository mappings;
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager transactionManager;

    private UUID userId;

    @BeforeEach
    void createUser() {
        userId = UUID.randomUUID();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into users (id, email, password_hash, email_verified, created_at, updated_at)
                values (?, ?, ?, false, ?, ?)
                """, userId, "catalog-" + userId + "@example.com", "hash", now, now);
    }

    @Test
    void remembersLatestDashboardNameForExternalCourseId() {
        catalog.remember(userId, List.of(course("3210", "Capstone디자인")));
        catalog.remember(userId, List.of(course(
                "3210", "Capstone디자인(산학협력프로젝트)")));

        assertThat(catalog.namesByExternalId(userId))
                .containsExactlyEntriesOf(java.util.Map.of(
                        "3210", "Capstone디자인(산학협력프로젝트)"));
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void concurrentNameAndCourseLinkUpdatesPreserveBothFields() throws Exception {
        catalog.remember(userId, List.of(course("3210", "기존 과목명")));
        UUID courseId = UUID.randomUUID();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbc.update("""
                insert into courses
                    (id, user_id, name, normalized_name, color, created_at, updated_at)
                values (?, ?, ?, ?, '#2563EB', ?, ?)
                """, courseId, userId, "새 과목명", "새 과목명", now, now);

        CountDownLatch bothLoaded = new CountDownLatch(2);
        CountDownLatch startNameUpdate = new CountDownLatch(1);
        CountDownLatch nameCommitted = new CountDownLatch(1);
        ExecutorService executor = Executors.newFixedThreadPool(2);
        TransactionTemplate transactions = new TransactionTemplate(transactionManager);
        Future<?> nameUpdate = executor.submit(() -> {
            transactions.executeWithoutResult(status -> {
                EcampusCourseMapping mapping = mappings
                        .findByUserIdAndExternalCourseId(userId, "3210")
                        .orElseThrow();
                bothLoaded.countDown();
                await(startNameUpdate);
                mapping.rename("새 과목명", java.time.Instant.now());
                mappings.saveAndFlush(mapping);
            });
            nameCommitted.countDown();
        });
        Future<?> courseLinkUpdate = executor.submit(() -> transactions.executeWithoutResult(status -> {
            EcampusCourseMapping mapping = mappings
                    .findByUserIdAndExternalCourseId(userId, "3210")
                    .orElseThrow();
            bothLoaded.countDown();
            await(nameCommitted);
            mapping.assignCourse(courseId, java.time.Instant.now());
            mappings.saveAndFlush(mapping);
        }));

        try {
            assertThat(bothLoaded.await(5, TimeUnit.SECONDS)).isTrue();
            startNameUpdate.countDown();
            nameUpdate.get(5, TimeUnit.SECONDS);
            courseLinkUpdate.get(5, TimeUnit.SECONDS);
        } finally {
            startNameUpdate.countDown();
            nameCommitted.countDown();
            executor.shutdownNow();
        }

        EcampusCourseCatalog.CourseMapping saved = catalog
                .coursesByExternalId(userId)
                .get("3210");
        assertThat(saved.courseName()).isEqualTo("새 과목명");
        assertThat(saved.courseId()).isEqualTo(courseId);
    }

    private EcampusCourseLink course(String id, String name) {
        return new EcampusCourseLink(
                id,
                name,
                URI.create("https://ecampus.sejong.ac.kr/course/view.php?id=" + id));
    }

    private void await(CountDownLatch latch) {
        try {
            if (!latch.await(5, TimeUnit.SECONDS)) {
                throw new IllegalStateException("Timed out waiting for test synchronization");
            }
        } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Interrupted while waiting for test synchronization", exception);
        }
    }
}
