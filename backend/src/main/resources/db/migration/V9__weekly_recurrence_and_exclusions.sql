ALTER TABLE recurring_schedules
    ADD COLUMN registration_start_date date,
    ADD COLUMN weekday varchar(12);

UPDATE recurring_schedules
SET registration_start_date = first_date,
    weekday = CASE EXTRACT(ISODOW FROM first_date)
        WHEN 1 THEN 'MONDAY'
        WHEN 2 THEN 'TUESDAY'
        WHEN 3 THEN 'WEDNESDAY'
        WHEN 4 THEN 'THURSDAY'
        WHEN 5 THEN 'FRIDAY'
        WHEN 6 THEN 'SATURDAY'
        ELSE 'SUNDAY'
    END,
    interval_weeks = 1,
    relative_amount = CASE
        WHEN deadline_mode = 'RELATIVE' AND relative_unit = 'WEEK'
            THEN LEAST(relative_amount * 7, 30)
        WHEN deadline_mode = 'RELATIVE' THEN LEAST(relative_amount, 30)
        ELSE relative_amount
    END,
    relative_unit = CASE WHEN deadline_mode = 'RELATIVE' THEN 'DAY' ELSE relative_unit END;

ALTER TABLE recurring_schedules
    ALTER COLUMN registration_start_date SET NOT NULL,
    ALTER COLUMN weekday SET NOT NULL;

DO $$
DECLARE constraint_name text;
BEGIN
    FOR constraint_name IN
        SELECT conname
        FROM pg_constraint
        WHERE conrelid = 'recurring_schedules'::regclass
          AND contype = 'c'
          AND (pg_get_constraintdef(oid) LIKE '%deadline_mode%'
               OR pg_get_constraintdef(oid) LIKE '%fixed_deadline%')
    LOOP
        EXECUTE format('ALTER TABLE recurring_schedules DROP CONSTRAINT %I', constraint_name);
    END LOOP;
END $$;

ALTER TABLE recurring_schedules
    ADD CONSTRAINT recurring_schedules_weekday_check
        CHECK (weekday IN ('MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY',
                           'FRIDAY', 'SATURDAY', 'SUNDAY')),
    ADD CONSTRAINT recurring_schedules_deadline_mode_v2_check
        CHECK (deadline_mode IN ('SAME_DAY', 'FIXED_DATE', 'RELATIVE')),
    ADD CONSTRAINT recurring_schedules_deadline_values_v2_check
        CHECK (
            (deadline_mode = 'SAME_DAY' AND fixed_deadline IS NULL
                AND relative_amount IS NULL AND relative_unit IS NULL)
            OR
            (deadline_mode = 'FIXED_DATE' AND fixed_deadline IS NOT NULL
                AND relative_amount IS NULL AND relative_unit IS NULL)
            OR
            (deadline_mode = 'RELATIVE' AND fixed_deadline IS NULL
                AND relative_amount BETWEEN 1 AND 30 AND relative_unit = 'DAY')
        );

CREATE TABLE recurring_schedule_exclusions (
    schedule_id uuid NOT NULL REFERENCES recurring_schedules (id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    occurrence_number integer NOT NULL CHECK (occurrence_number > 0),
    created_at timestamptz NOT NULL,
    PRIMARY KEY (schedule_id, occurrence_number)
);

CREATE INDEX idx_recurring_schedule_exclusions_user
    ON recurring_schedule_exclusions (user_id, schedule_id);
