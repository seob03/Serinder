create table ecampus_learning_progress_syncs (
    user_id uuid primary key references users(id) on delete cascade,
    last_synced_at timestamptz not null
);

create table ecampus_learning_progress (
    id uuid primary key,
    user_id uuid not null references users(id) on delete cascade,
    external_course_id varchar(255) not null,
    course_name varchar(255) not null,
    my_rate double precision not null check (my_rate between 0 and 100),
    high_rate double precision not null check (high_rate between 0 and 100),
    updated_at timestamptz not null,
    constraint uq_ecampus_learning_progress_user_course
        unique (user_id, external_course_id)
);

create index idx_ecampus_learning_progress_user
    on ecampus_learning_progress(user_id);
