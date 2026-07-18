create table todo_folders (
    id uuid primary key,
    user_id uuid not null references users (id) on delete cascade,
    name varchar(200) not null,
    collapsed boolean not null default false,
    created_at timestamptz not null,
    updated_at timestamptz not null,
    unique (user_id, id)
);

alter table personal_todos
    add column ends_at timestamptz,
    add column color varchar(7) not null default '#2563EB',
    add column important boolean not null default false,
    add column folder_id uuid,
    add column display_order integer not null default 0,
    add constraint personal_todos_color_palette_check check (color in (
        '#2563EB', '#7C3AED', '#DB2777', '#DC2626',
        '#EA580C', '#CA8A04', '#16A34A', '#0891B2'
    )),
    add constraint personal_todos_display_order_check check (display_order >= 0),
    add constraint personal_todos_range_check check (ends_at is null or ends_at > due_at),
    add constraint personal_todos_folder_fk foreign key (user_id, folder_id)
        references todo_folders (user_id, id);

create index todo_folders_user_name_idx on todo_folders (user_id, name);
create index personal_todos_user_range_idx on personal_todos (user_id, due_at, ends_at);
