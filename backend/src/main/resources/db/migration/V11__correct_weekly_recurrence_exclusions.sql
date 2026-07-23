-- V10 intentionally remains immutable because it may already be present in a
-- developer database. Correct legacy exclusion numbers and off-grid protected
-- Todos in this follow-up migration.

-- A protected Todo moved away from its generated weekday was assigned a
-- synthetic number by V10. It must not occupy a future generated weekly slot.
UPDATE personal_todos todo
SET occurrence_number = null
FROM recurring_schedules schedule
WHERE todo.recurring_schedule_id = schedule.id
  AND (
      (todo.due_at AT TIME ZONE 'Asia/Seoul')::date < schedule.first_date
      OR MOD(
          (todo.due_at AT TIME ZONE 'Asia/Seoul')::date - schedule.first_date,
          7
      ) <> 0
  );

-- Infer the former cadence from a surviving generated title and its weekly
-- slot. For sparse schedules where no such evidence survives, expand each
-- exclusion to every possible legacy cadence. This deliberately prefers
-- keeping too few generated Todos over resurrecting something the user
-- explicitly deleted.
CREATE TEMPORARY TABLE weekly_exclusion_map ON COMMIT DROP AS
WITH schedule_bounds AS (
    SELECT schedule.id AS schedule_id,
           ((schedule.repeat_until - schedule.first_date) / 7) + 1 AS weekly_count
    FROM recurring_schedules schedule
),
cadence_candidates AS (
    SELECT todo.recurring_schedule_id AS schedule_id,
           (
               (todo.occurrence_number - 1)
               / (substring(todo.title from ' ([0-9]+)회차$')::integer - 1)
           ) AS interval_weeks
    FROM personal_todos todo
    WHERE todo.recurring_schedule_id IS NOT NULL
      AND todo.occurrence_number > 1
      AND todo.title ~ ' [0-9]+회차$'
      AND substring(todo.title from ' ([0-9]+)회차$')::integer > 1
      AND MOD(
          todo.occurrence_number - 1,
          substring(todo.title from ' ([0-9]+)회차$')::integer - 1
      ) = 0
      AND (
          (todo.occurrence_number - 1)
          / (substring(todo.title from ' ([0-9]+)회차$')::integer - 1)
      ) > 1
),
inferred_cadence AS (
    SELECT candidate.schedule_id,
           MAX(candidate.interval_weeks) AS interval_weeks
    FROM cadence_candidates candidate
    GROUP BY candidate.schedule_id
),
expanded AS (
    SELECT exclusion.schedule_id,
           exclusion.user_id,
           CASE
               WHEN cadence.interval_weeks IS NOT NULL
                   THEN 1 + ((exclusion.occurrence_number - 1) * cadence.interval_weeks)
               ELSE 1 + ((exclusion.occurrence_number - 1) * possible.interval_weeks)
           END AS occurrence_number
    FROM recurring_schedule_exclusions exclusion
    JOIN schedule_bounds bounds ON bounds.schedule_id = exclusion.schedule_id
    LEFT JOIN inferred_cadence cadence ON cadence.schedule_id = exclusion.schedule_id
    CROSS JOIN LATERAL generate_series(
        1,
        CASE
            WHEN cadence.interval_weeks IS NULL
                THEN GREATEST(
                    1,
                    (bounds.weekly_count - 1)
                    / GREATEST(exclusion.occurrence_number - 1, 1)
                )
            ELSE 1
        END
    ) AS possible(interval_weeks)
    WHERE exclusion.occurrence_number > 1
      AND 1 + (
          (exclusion.occurrence_number - 1)
          * COALESCE(cadence.interval_weeks, possible.interval_weeks)
      ) <= bounds.weekly_count
),
first_occurrences AS (
    SELECT exclusion.schedule_id, exclusion.user_id, 1 AS occurrence_number
    FROM recurring_schedule_exclusions exclusion
    WHERE exclusion.occurrence_number = 1
)
SELECT DISTINCT schedule_id, user_id, occurrence_number
FROM (
    SELECT * FROM expanded
    UNION ALL
    SELECT * FROM first_occurrences
) mapped;

DELETE FROM recurring_schedule_exclusions;

INSERT INTO recurring_schedule_exclusions (
    schedule_id, user_id, occurrence_number, created_at
)
SELECT schedule_id, user_id, occurrence_number, CURRENT_TIMESTAMP
FROM weekly_exclusion_map;

-- V10 may have filled a slot before its legacy exclusion was translated.
DELETE FROM personal_todos todo
USING recurring_schedule_exclusions exclusion
WHERE todo.recurring_schedule_id = exclusion.schedule_id
  AND todo.user_id = exclusion.user_id
  AND todo.occurrence_number = exclusion.occurrence_number;

-- Restore the remaining weekly gaps while respecting the corrected deletion
-- markers and every protected Todo that still owns an aligned slot.
INSERT INTO personal_todos (
    id, user_id, title, note, due_at, ends_at, all_day, completed, completed_at,
    color, important, folder_id, display_order, recurring_group_id,
    recurring_schedule_id, occurrence_number, detached, created_at, updated_at
)
SELECT
    gen_random_uuid(),
    schedule.user_id,
    schedule.base_title || ' ' || generated.occurrence_number || '회차',
    schedule.note,
    (
        schedule.first_date + ((generated.occurrence_number - 1) * 7)
    )::timestamp AT TIME ZONE 'Asia/Seoul',
    (
        CASE schedule.deadline_mode
            WHEN 'FIXED_DATE' THEN schedule.fixed_deadline
            ELSE schedule.first_date
                + ((generated.occurrence_number - 1) * 7)
                + schedule.relative_amount
        END + 1
    )::timestamp AT TIME ZONE 'Asia/Seoul',
    true, false, null, schedule.color, schedule.important, null, 0,
    schedule.id, schedule.id, generated.occurrence_number, false,
    CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
FROM recurring_schedules schedule
CROSS JOIN LATERAL generate_series(
    1, ((schedule.repeat_until - schedule.first_date) / 7) + 1
) AS generated(occurrence_number)
WHERE NOT EXISTS (
    SELECT 1
    FROM personal_todos existing
    WHERE existing.recurring_schedule_id = schedule.id
      AND existing.occurrence_number = generated.occurrence_number
)
AND NOT EXISTS (
    SELECT 1
    FROM recurring_schedule_exclusions exclusion
    WHERE exclusion.schedule_id = schedule.id
      AND exclusion.user_id = schedule.user_id
      AND exclusion.occurrence_number = generated.occurrence_number
);
