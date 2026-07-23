update imported_events
set source_status = 'ACTIVE'
where source_status = 'DELETED';

alter table imported_events
    drop constraint imported_events_source_status_check;

alter table imported_events
    add constraint imported_events_source_status_check
        check (source_status in ('ACTIVE', 'ARCHIVED'));

alter table personal_todos
    add column subject varchar(200);
