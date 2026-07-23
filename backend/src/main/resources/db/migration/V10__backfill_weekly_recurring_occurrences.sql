-- V9 changed the schedule contract to weekly. This follow-up migration keeps
-- the V9 checksum stable for databases that already applied it and upgrades
-- the materialized V8 occurrences without losing user state.

UPDATE recurring_schedules
SET fixed_deadline = GREATEST(
        fixed_deadline,
        first_date + (((repeat_until - first_date) / 7) * 7)
    )
WHERE deadline_mode = 'FIXED_DATE';

-- Map legacy occurrence numbers to their actual weekly slot before filling
-- gaps. A Todo edited onto a non-weekly source date is moved beyond the
-- generated range so its protected identity cannot collide with new slots.
UPDATE personal_todos todo
SET occurrence_number = CASE
        WHEN (todo.due_at AT TIME ZONE 'Asia/Seoul')::date >= schedule.first_date
             AND MOD(
                 (todo.due_at AT TIME ZONE 'Asia/Seoul')::date - schedule.first_date,
                 7
             ) = 0
            THEN (
                (todo.due_at AT TIME ZONE 'Asia/Seoul')::date - schedule.first_date
            ) / 7 + 1
        ELSE ((schedule.repeat_until - schedule.first_date) / 7) + 1
             + todo.occurrence_number
    END
FROM recurring_schedules schedule
WHERE todo.recurring_schedule_id = schedule.id;

-- Re-align only untouched future occurrences. Completed, detached, past, and
-- explicitly placed rows retain their dates and state.
UPDATE personal_todos todo
SET due_at = (
        schedule.first_date + ((todo.occurrence_number - 1) * 7)
    )::timestamp AT TIME ZONE 'Asia/Seoul',
    ends_at = (
        CASE schedule.deadline_mode
            WHEN 'FIXED_DATE' THEN schedule.fixed_deadline
            ELSE schedule.first_date
                + ((todo.occurrence_number - 1) * 7)
                + schedule.relative_amount
        END + 1
    )::timestamp AT TIME ZONE 'Asia/Seoul',
    updated_at = CURRENT_TIMESTAMP
FROM recurring_schedules schedule
WHERE todo.recurring_schedule_id = schedule.id
  AND NOT todo.completed
  AND NOT todo.detached
  AND (todo.due_at AT TIME ZONE 'Asia/Seoul')::date >=
      (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Seoul')::date
  AND NOT EXISTS (
      SELECT 1
      FROM calendar_item_placements placement
      WHERE placement.user_id = todo.user_id
        AND placement.item_type = 'PERSONAL_TODO'
        AND placement.item_id = todo.id
        AND placement.user_modified
  );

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
);
