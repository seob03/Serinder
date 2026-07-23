CREATE TABLE calendar_item_placements (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    item_type varchar(32) NOT NULL,
    item_id uuid NOT NULL,
    scheduled_date date,
    folder_id uuid,
    display_order integer NOT NULL DEFAULT 0,
    user_modified boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CONSTRAINT calendar_item_placements_item_type_check
        CHECK (item_type IN ('IMPORTED_EVENT', 'PERSONAL_TODO')),
    CONSTRAINT calendar_item_placements_display_order_check CHECK (display_order >= 0),
    CONSTRAINT calendar_item_placements_location_check
        CHECK (scheduled_date IS NULL OR folder_id IS NULL),
    CONSTRAINT calendar_item_placements_folder_fk
        FOREIGN KEY (user_id, folder_id) REFERENCES todo_folders (user_id, id),
    CONSTRAINT calendar_item_placements_unique_item UNIQUE (user_id, item_type, item_id)
);

CREATE INDEX calendar_item_placements_user_date_idx
    ON calendar_item_placements (user_id, scheduled_date);
CREATE INDEX calendar_item_placements_user_library_idx
    ON calendar_item_placements (user_id, folder_id, display_order)
    WHERE scheduled_date IS NULL;
