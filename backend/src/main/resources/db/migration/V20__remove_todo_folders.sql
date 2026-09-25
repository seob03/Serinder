update personal_todos set folder_id = null where folder_id is not null;
update calendar_item_placements set folder_id = null where folder_id is not null;

drop index if exists calendar_item_placements_user_library_idx;
drop index if exists todo_folders_user_display_order_idx;
drop index if exists todo_folders_user_name_idx;

alter table calendar_item_placements drop constraint if exists calendar_item_placements_location_check;
alter table calendar_item_placements drop constraint if exists calendar_item_placements_folder_fk;
alter table calendar_item_placements drop column folder_id;

alter table personal_todos drop constraint if exists personal_todos_folder_fk;
alter table personal_todos drop column folder_id;

drop table todo_folders;
