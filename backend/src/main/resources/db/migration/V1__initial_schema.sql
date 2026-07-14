create table users (
    id uuid primary key,
    email varchar(320) not null unique,
    password_hash varchar(255) not null,
    email_verified boolean not null default false,
    created_at timestamp with time zone not null,
    updated_at timestamp with time zone not null
);
