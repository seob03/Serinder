package com.serinder.recurrence;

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

class WeeklyRecurrenceMigrationTest {
    private static final PostgreSQLContainer<?> POSTGRES =
            new PostgreSQLContainer<>(DockerImageName.parse("pgvector/pgvector:pg17")
                    .asCompatibleSubstituteFor("postgres"));

    static { POSTGRES.start(); }

    @Test
    void upgradesMaterializedBiweeklyOccurrencesToTheWeeklyContract() throws Exception {
        migrateTo("8");
        UUID userId = UUID.randomUUID();
        UUID scheduleId = UUID.randomUUID();
        UUID sparseScheduleId = UUID.randomUUID();
        UUID completedOccurrenceId = UUID.randomUUID();
        try (Connection connection = connection(); Statement sql = connection.createStatement()) {
            sql.executeUpdate("""
                    insert into users (id, email, password_hash, email_verified, created_at, updated_at)
                    values ('%s', 'migration@example.com', 'hash', true, now(), now())
                    """.formatted(userId));
            sql.executeUpdate("""
                    insert into recurring_schedules (
                        id, user_id, base_title, first_date, interval_weeks, repeat_until,
                        deadline_mode, fixed_deadline, relative_amount, relative_unit,
                        color, important, note, created_at, updated_at
                    ) values (
                        '%s', '%s', '격주 강의', '2030-07-01', 2, '2030-08-12',
                        'RELATIVE', null, 1, 'WEEK', '#2563EB', false, null, now(), now()
                    )
                    """.formatted(scheduleId, userId));
            sql.executeUpdate("""
                    insert into recurring_schedules (
                        id, user_id, base_title, first_date, interval_weeks, repeat_until,
                        deadline_mode, fixed_deadline, relative_amount, relative_unit,
                        color, important, note, created_at, updated_at
                    ) values (
                        '%s', '%s', '성긴 격주 강의', '2030-07-01', 2, '2030-08-12',
                        'RELATIVE', null, 1, 'WEEK', '#2563EB', false, null, now(), now()
                    )
                    """.formatted(sparseScheduleId, userId));
            insertOccurrence(sql, UUID.randomUUID(), userId, scheduleId, 1, "2030-07-01", false);
            insertOccurrence(sql, UUID.randomUUID(), userId, scheduleId, 2, "2030-07-15", false);
            insertOccurrence(sql, completedOccurrenceId, userId, scheduleId, 3, "2030-07-30", true);
            insertOccurrence(sql, UUID.randomUUID(), userId, scheduleId, 4, "2030-08-12", false);
            insertOccurrence(sql, UUID.randomUUID(), userId, sparseScheduleId, 1, "2030-07-01", false);
        }

        migrateTo("9");
        try (Connection connection = connection(); Statement sql = connection.createStatement()) {
            sql.executeUpdate("""
                    insert into recurring_schedule_exclusions (
                        schedule_id, user_id, occurrence_number, created_at
                    ) values
                        ('%s', '%s', 2, now()),
                        ('%s', '%s', 2, now())
                    """.formatted(scheduleId, userId, sparseScheduleId, userId));
            sql.executeUpdate("""
                    delete from personal_todos
                    where recurring_schedule_id in ('%s', '%s') and occurrence_number = 2
                    """.formatted(scheduleId, sparseScheduleId));
        }
        migrateTo("11");

        try (Connection connection = connection(); Statement sql = connection.createStatement()) {
            ResultSet schedule = sql.executeQuery("""
                    select interval_weeks, relative_amount, relative_unit
                    from recurring_schedules where id = '%s'
                    """.formatted(scheduleId));
            assertThat(schedule.next()).isTrue();
            assertThat(schedule.getInt("interval_weeks")).isEqualTo(1);
            assertThat(schedule.getInt("relative_amount")).isEqualTo(7);
            assertThat(schedule.getString("relative_unit")).isEqualTo("DAY");

            ResultSet occurrences = sql.executeQuery("""
                    select id, occurrence_number,
                           (due_at at time zone 'Asia/Seoul')::date as due_date,
                           (ends_at at time zone 'Asia/Seoul')::date as end_date,
                           completed
                    from personal_todos
                    where recurring_schedule_id = '%s'
                    order by occurrence_number
                    """.formatted(scheduleId));
            List<String> rows = new ArrayList<>();
            while (occurrences.next()) {
                Integer occurrenceNumber = occurrences.getObject("occurrence_number", Integer.class);
                rows.add("%s:%s:%s".formatted(
                        occurrenceNumber,
                        occurrences.getDate("due_date"),
                        occurrences.getDate("end_date")));
                if (occurrences.getObject("id", UUID.class).equals(completedOccurrenceId)) {
                    assertThat(occurrences.getBoolean("completed")).isTrue();
                }
            }
            assertThat(rows).containsExactly(
                    "1:2030-07-01:2030-07-09",
                    "2:2030-07-08:2030-07-16",
                    "4:2030-07-22:2030-07-30",
                    "5:2030-07-29:2030-08-06",
                    "6:2030-08-05:2030-08-13",
                    "7:2030-08-12:2030-08-20",
                    "null:2030-07-30:2030-08-07");

            ResultSet sparseOccurrences = sql.executeQuery("""
                    select occurrence_number
                    from personal_todos
                    where recurring_schedule_id = '%s'
                    order by occurrence_number
                    """.formatted(sparseScheduleId));
            List<Integer> sparseNumbers = new ArrayList<>();
            while (sparseOccurrences.next()) {
                sparseNumbers.add(sparseOccurrences.getInt("occurrence_number"));
            }
            assertThat(sparseNumbers).containsExactly(1);
        }
    }

    private void insertOccurrence(
            Statement sql, UUID id, UUID userId, UUID scheduleId,
            int occurrenceNumber, String dueDate, boolean completed) throws Exception {
        sql.executeUpdate("""
                insert into personal_todos (
                    id, user_id, title, note, due_at, ends_at, all_day, completed, completed_at,
                    color, important, folder_id, display_order, recurring_group_id,
                    recurring_schedule_id, occurrence_number, detached, created_at, updated_at
                ) values (
                    '%s', '%s', '격주 강의 %d회차', null,
                    '%s 00:00:00+09', '%s 00:00:00+09'::timestamptz + interval '8 days',
                    true, %s, %s, '#2563EB', false, null, 0, '%s', '%s', %d, false, now(), now()
                )
                """.formatted(
                id, userId, occurrenceNumber, dueDate, dueDate, completed,
                completed ? "now()" : "null", scheduleId, scheduleId, occurrenceNumber));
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
}
