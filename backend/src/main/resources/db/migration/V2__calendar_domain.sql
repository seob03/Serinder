create table courses (
    id uuid primary key,
    user_id uuid not null references users (id) on delete cascade,
    name varchar(255) not null,
    normalized_name varchar(255) not null,
    color varchar(7) not null,
    created_at timestamptz not null,
    updated_at timestamptz not null,
    unique (user_id, normalized_name),
    unique (user_id, id)
);

create table import_histories (
    id uuid primary key,
    user_id uuid not null references users (id) on delete cascade,
    original_filename varchar(255) not null,
    status varchar(16) not null check (status in ('PROCESSING', 'SUCCEEDED', 'FAILED')),
    created_count integer not null default 0 check (created_count >= 0),
    updated_count integer not null default 0 check (updated_count >= 0),
    archived_count integer not null default 0 check (archived_count >= 0),
    skipped_count integer not null default 0 check (skipped_count >= 0),
    error_summary varchar(500),
    imported_at timestamptz not null,
    unique (user_id, id)
);

create table imported_events (
    id uuid primary key,
    user_id uuid not null references users (id) on delete cascade,
    course_id uuid not null,
    source_uid varchar(512) not null,
    summary varchar(500) not null,
    description text,
    starts_at timestamptz not null,
    ends_at timestamptz,
    all_day boolean not null,
    source_last_modified timestamptz,
    source_status varchar(16) not null check (source_status in ('ACTIVE', 'ARCHIVED')),
    last_seen_import_id uuid,
    created_at timestamptz not null,
    updated_at timestamptz not null,
    unique (user_id, source_uid),
    unique (user_id, id),
    foreign key (user_id, course_id) references courses (user_id, id),
    foreign key (user_id, last_seen_import_id) references import_histories (user_id, id)
);

create table event_states (
    id uuid primary key,
    user_id uuid not null references users (id) on delete cascade,
    event_id uuid not null,
    completed boolean not null default false,
    completed_at timestamptz,
    note text,
    created_at timestamptz not null,
    updated_at timestamptz not null,
    unique (user_id, event_id),
    foreign key (user_id, event_id) references imported_events (user_id, id) on delete cascade
);

create table personal_todos (
    id uuid primary key,
    user_id uuid not null references users (id) on delete cascade,
    title varchar(500) not null,
    note text,
    due_at timestamptz not null,
    all_day boolean not null,
    completed boolean not null default false,
    completed_at timestamptz,
    created_at timestamptz not null,
    updated_at timestamptz not null
);

create index imported_events_user_starts_at_idx on imported_events (user_id, starts_at);
create index personal_todos_user_due_at_idx on personal_todos (user_id, due_at);
create index import_histories_user_imported_at_idx on import_histories (user_id, imported_at desc);
