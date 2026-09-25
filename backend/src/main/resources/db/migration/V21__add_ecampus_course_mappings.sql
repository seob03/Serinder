CREATE TABLE ecampus_course_mappings (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    external_course_id varchar(255) NOT NULL,
    course_name varchar(255) NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CONSTRAINT ecampus_course_mappings_user_external_unique
        UNIQUE (user_id, external_course_id)
);

CREATE INDEX ecampus_course_mappings_user_id_idx
    ON ecampus_course_mappings (user_id);
