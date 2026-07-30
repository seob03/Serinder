package com.serinder.ecampus.rag;

import static org.assertj.core.api.Assertions.assertThat;

import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

class PgvectorMigrationTest {
    private static final DockerImageName PGVECTOR =
            DockerImageName.parse("pgvector/pgvector:pg17")
                    .asCompatibleSubstituteFor("postgres");
    private static final PostgreSQLContainer<?> POSTGRES =
            new PostgreSQLContainer<>(PGVECTOR);
    private static JdbcTemplate jdbc;

    @BeforeAll
    static void migrate() {
        POSTGRES.start();
        Flyway.configure()
                .dataSource(
                        POSTGRES.getJdbcUrl(),
                        POSTGRES.getUsername(),
                        POSTGRES.getPassword())
                .load()
                .migrate();
        jdbc = new JdbcTemplate(new DriverManagerDataSource(
                POSTGRES.getJdbcUrl(),
                POSTGRES.getUsername(),
                POSTGRES.getPassword()));
    }

    @Test
    void createsVectorStoreWithUserScopedUniqueConstraints() {
        String vectorVersion = jdbc.queryForObject(
                "select extversion from pg_extension where extname = 'vector'",
                String.class);
        String columnType = jdbc.queryForObject("""
                select format_type(atttypid, atttypmod)
                from pg_attribute
                where attrelid = 'ecampus_document_chunks'::regclass
                  and attname = 'embedding'
                """, String.class);

        assertThat(vectorVersion).isNotBlank();
        assertThat(columnType).isEqualTo("vector(1536)");
        assertThat(uniqueConstraintNames()).contains(
                "uq_ecampus_document_source",
                "uq_ecampus_document_chunk");
    }

    private java.util.List<String> uniqueConstraintNames() {
        return jdbc.queryForList("""
                select conname
                from pg_constraint
                where contype = 'u'
                  and conrelid in (
                    'ecampus_documents'::regclass,
                    'ecampus_document_chunks'::regclass
                  )
                order by conname
                """, String.class);
    }
}
