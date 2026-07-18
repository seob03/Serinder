alter table event_states
    add column important boolean not null default false,
    add column display_order integer not null default 0,
    add constraint event_states_display_order_check check (display_order >= 0);

create table calendar_subscriptions (
    id uuid primary key,
    user_id uuid not null references users (id) on delete cascade,
    encrypted_url bytea not null,
    encryption_iv bytea not null,
    active boolean not null default true,
    last_refreshed_at timestamptz,
    last_error varchar(100),
    last_error_at timestamptz,
    created_at timestamptz not null,
    updated_at timestamptz not null,
    unique (user_id),
    check (octet_length(encryption_iv) = 12)
);

create index calendar_subscriptions_active_idx
    on calendar_subscriptions (active) where active = true;
