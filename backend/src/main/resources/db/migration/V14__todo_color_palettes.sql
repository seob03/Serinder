CREATE TABLE todo_color_palettes (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    color varchar(7) NOT NULL,
    label varchar(100),
    built_in boolean NOT NULL DEFAULT false,
    display_order integer NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CONSTRAINT todo_color_palettes_color_hex_check CHECK (color ~ '^#[0-9A-Fa-f]{6}$'),
    CONSTRAINT todo_color_palettes_display_order_check CHECK (display_order >= 0),
    CONSTRAINT todo_color_palettes_user_color_unique UNIQUE (user_id, color)
);

CREATE INDEX todo_color_palettes_user_order_idx
    ON todo_color_palettes (user_id, display_order, id);

ALTER TABLE personal_todos
    DROP CONSTRAINT personal_todos_color_palette_check,
    ADD CONSTRAINT personal_todos_color_hex_check CHECK (color ~ '^#[0-9A-Fa-f]{6}$');

ALTER TABLE recurring_schedules
    ADD CONSTRAINT recurring_schedules_color_hex_check CHECK (color ~ '^#[0-9A-Fa-f]{6}$');

ALTER TABLE courses
    ADD CONSTRAINT courses_color_hex_check CHECK (color ~ '^#[0-9A-Fa-f]{6}$');
