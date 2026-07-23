alter table imported_events
    drop constraint imported_events_source_status_check;

alter table imported_events
    add constraint imported_events_source_status_check
        check (source_status in ('ACTIVE', 'ARCHIVED', 'DELETED'));

alter table todo_folders
    add column display_order integer not null default 0;

with ranked as (
    select id, row_number() over (partition by user_id order by name, id) - 1 as position
    from todo_folders
)
update todo_folders
set display_order = ranked.position
from ranked
where todo_folders.id = ranked.id;

alter table todo_folders
    add constraint todo_folders_display_order_nonnegative check (display_order >= 0);

create index todo_folders_user_display_order_idx
    on todo_folders (user_id, display_order, id);
