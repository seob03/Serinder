ALTER TABLE personal_todos ADD COLUMN recurring_group_id UUID;
CREATE INDEX idx_personal_todos_recurring_group ON personal_todos (recurring_group_id);
