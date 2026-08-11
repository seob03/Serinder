alter table calendar_item_placements
    add column planned_start_at timestamp with time zone,
    add column planned_end_at timestamp with time zone;

alter table calendar_item_placements
    add constraint ck_calendar_item_planned_time_pair
        check ((planned_start_at is null and planned_end_at is null)
            or (planned_start_at is not null and planned_end_at is not null
                and planned_end_at > planned_start_at));

create index idx_calendar_item_placements_planned_start
    on calendar_item_placements (user_id, planned_start_at)
    where planned_start_at is not null;
