create table calendar_item_order_overrides (
    id uuid primary key,
    user_id uuid not null references users (id) on delete cascade,
    calendar_date date not null,
    item_type varchar(32) not null check (item_type in ('IMPORTED_EVENT', 'PERSONAL_TODO')),
    item_id uuid not null,
    display_order integer not null check (display_order >= 0),
    created_at timestamptz not null,
    updated_at timestamptz not null,
    unique (user_id, calendar_date, item_type, item_id)
);

create index calendar_item_order_overrides_user_date_idx
    on calendar_item_order_overrides (user_id, calendar_date);
