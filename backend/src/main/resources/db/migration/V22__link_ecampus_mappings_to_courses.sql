ALTER TABLE ecampus_course_mappings
    ADD COLUMN course_id uuid,
    ADD CONSTRAINT ecampus_course_mappings_course_fk
        FOREIGN KEY (user_id, course_id) REFERENCES courses (user_id, id);

DROP INDEX ecampus_course_mappings_user_id_idx;
