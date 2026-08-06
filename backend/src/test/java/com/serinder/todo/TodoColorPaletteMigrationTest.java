package com.serinder.todo;

import static org.assertj.core.api.Assertions.assertThat;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.ResultSet;
import java.sql.Statement;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.flywaydb.core.Flyway;
import org.flywaydb.core.api.MigrationVersion;
import org.junit.jupiter.api.Test;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

class TodoColorPaletteMigrationTest {
    private static final PostgreSQLContainer<?> POSTGRES =
            new PostgreSQLContainer<>(DockerImageName.parse("pgvector/pgvector:pg17")
                    .asCompatibleSubstituteFor("postgres"));

    static {
        POSTGRES.start();
    }

    @Test
    void upgradesEveryUserToNamedEditableColorsAndRemovesNotes() throws Exception {
        migrateTo("15");
        UUID existingPaletteUserId = UUID.randomUUID();
        UUID emptyPaletteUserId = UUID.randomUUID();

        try (Connection connection = connection(); Statement sql = connection.createStatement()) {
            insertUser(sql, existingPaletteUserId, "palette@example.com");
            insertUser(sql, emptyPaletteUserId, "empty@example.com");
            insertColor(sql, existingPaletteUserId, "#DB2777", "분홍", true, 0);
            insertColor(sql, existingPaletteUserId, "#CA8A04", "노랑", true, 1);
            insertColor(sql, existingPaletteUserId, "#16A34A", "초록", true, 2);
            insertColor(sql, existingPaletteUserId, "#2563EB", "파랑", true, 3);
            insertColor(sql, existingPaletteUserId, "#6D28D9", null, false, 4);
        }

        migrateTo("16");

        assertThat(colorsFor(existingPaletteUserId)).containsExactly(
                new ColorRow("기본 색상 1", "#7B2336"),
                new ColorRow("기본 색상 2", "#2563EB"),
                new ColorRow("사용자 색상 1", "#6D28D9"));
        assertThat(colorsFor(emptyPaletteUserId)).containsExactly(
                new ColorRow("기본 색상 1", "#7B2336"),
                new ColorRow("기본 색상 2", "#2563EB"));
        assertThat(columnExists("todo_color_palettes", "built_in")).isFalse();
        assertThat(columnNullable("todo_color_palettes", "label")).isEqualTo("NO");
        assertThat(columnExists("personal_todos", "note")).isFalse();
        assertThat(columnExists("event_states", "note")).isFalse();
        assertThat(columnExists("recurring_schedules", "note")).isFalse();
    }

    private void insertUser(Statement sql, UUID userId, String email) throws Exception {
        sql.executeUpdate("""
                insert into users (id, email, password_hash, email_verified, created_at, updated_at)
                values ('%s', '%s', 'hash', true, now(), now())
                """.formatted(userId, email));
    }

    private void insertColor(
            Statement sql, UUID userId, String color, String label, boolean builtIn, int displayOrder)
            throws Exception {
        String sqlLabel = label == null ? "null" : "'%s'".formatted(label);
        sql.executeUpdate("""
                insert into todo_color_palettes (
                    id, user_id, color, label, built_in, display_order, created_at, updated_at
                ) values ('%s', '%s', '%s', %s, %s, %d, now(), now())
                """.formatted(UUID.randomUUID(), userId, color, sqlLabel, builtIn, displayOrder));
    }

    private List<ColorRow> colorsFor(UUID userId) throws Exception {
        try (Connection connection = connection(); Statement sql = connection.createStatement()) {
            ResultSet rows = sql.executeQuery("""
                    select label, color
                    from todo_color_palettes
                    where user_id = '%s'
                    order by display_order, id
                    """.formatted(userId));
            List<ColorRow> colors = new ArrayList<>();
            while (rows.next()) {
                colors.add(new ColorRow(rows.getString("label"), rows.getString("color")));
            }
            return colors;
        }
    }

    private boolean columnExists(String table, String column) throws Exception {
        try (Connection connection = connection(); Statement sql = connection.createStatement()) {
            ResultSet result = sql.executeQuery("""
                    select exists (
                        select 1 from information_schema.columns
                        where table_schema = 'public' and table_name = '%s' and column_name = '%s'
                    )
                    """.formatted(table, column));
            result.next();
            return result.getBoolean(1);
        }
    }

    private String columnNullable(String table, String column) throws Exception {
        try (Connection connection = connection(); Statement sql = connection.createStatement()) {
            ResultSet result = sql.executeQuery("""
                    select is_nullable from information_schema.columns
                    where table_schema = 'public' and table_name = '%s' and column_name = '%s'
                    """.formatted(table, column));
            assertThat(result.next()).isTrue();
            return result.getString(1);
        }
    }

    private void migrateTo(String version) {
        Flyway.configure()
                .dataSource(POSTGRES.getJdbcUrl(), POSTGRES.getUsername(), POSTGRES.getPassword())
                .target(MigrationVersion.fromVersion(version))
                .load()
                .migrate();
    }

    private Connection connection() throws Exception {
        return DriverManager.getConnection(
                POSTGRES.getJdbcUrl(), POSTGRES.getUsername(), POSTGRES.getPassword());
    }

    private record ColorRow(String label, String color) {}
}
