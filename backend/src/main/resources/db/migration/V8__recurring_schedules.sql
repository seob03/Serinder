CREATE TABLE recurring_schedules (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    base_title varchar(500) NOT NULL,
    first_date date NOT NULL,
    interval_weeks integer NOT NULL CHECK (interval_weeks > 0),
    repeat_until date NOT NULL,
    deadline_mode varchar(16) NOT NULL CHECK (deadline_mode IN ('FIXED_DATE', 'RELATIVE')),
    fixed_deadline date,
    relative_amount integer,
    relative_unit varchar(8) CHECK (relative_unit IN ('DAY', 'WEEK')),
    color varchar(7) NOT NULL,
    important boolean NOT NULL DEFAULT false,
    note text,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    UNIQUE (user_id, id),
    CHECK (repeat_until >= first_date),
    CHECK (
        (deadline_mode = 'FIXED_DATE' AND fixed_deadline IS NOT NULL
            AND relative_amount IS NULL AND relative_unit IS NULL)
        OR
        (deadline_mode = 'RELATIVE' AND fixed_deadline IS NULL
            AND relative_amount > 0 AND relative_unit IS NOT NULL)
    )
);

ALTER TABLE personal_todos
    ADD COLUMN recurring_schedule_id uuid,
    ADD COLUMN occurrence_number integer,
    ADD COLUMN detached boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT personal_todos_recurring_schedule_fk
        FOREIGN KEY (user_id, recurring_schedule_id)
        REFERENCES recurring_schedules (user_id, id) ON DELETE SET NULL,
    ADD CONSTRAINT personal_todos_occurrence_number_check
        CHECK (occurrence_number IS NULL OR occurrence_number > 0);

CREATE INDEX idx_personal_todos_recurring_schedule
    ON personal_todos (recurring_schedule_id, occurrence_number);
CREATE INDEX idx_recurring_schedules_user ON recurring_schedules (user_id, first_date);
