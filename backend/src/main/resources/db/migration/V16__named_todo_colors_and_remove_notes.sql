DELETE FROM todo_color_palettes
WHERE built_in = true
  AND upper(color) IN ('#DB2777', '#CA8A04', '#16A34A');

UPDATE todo_color_palettes
SET label = '기본 색상 1',
    built_in = false,
    updated_at = now()
WHERE upper(color) = '#7B2336';

UPDATE todo_color_palettes
SET label = '기본 색상 2',
    built_in = false,
    updated_at = now()
WHERE upper(color) = '#2563EB';

INSERT INTO todo_color_palettes (
    id, user_id, color, label, built_in, display_order, created_at, updated_at
)
SELECT gen_random_uuid(), users.id, '#7B2336', '기본 색상 1', false,
       COALESCE(MAX(palette.display_order), -1) + 1, now(), now()
FROM users
LEFT JOIN todo_color_palettes palette ON palette.user_id = users.id
WHERE NOT EXISTS (
    SELECT 1
    FROM todo_color_palettes existing
    WHERE existing.user_id = users.id AND upper(existing.color) = '#7B2336'
)
GROUP BY users.id;

INSERT INTO todo_color_palettes (
    id, user_id, color, label, built_in, display_order, created_at, updated_at
)
SELECT gen_random_uuid(), users.id, '#2563EB', '기본 색상 2', false,
       COALESCE(MAX(palette.display_order), -1) + 1, now(), now()
FROM users
LEFT JOIN todo_color_palettes palette ON palette.user_id = users.id
WHERE NOT EXISTS (
    SELECT 1
    FROM todo_color_palettes existing
    WHERE existing.user_id = users.id AND upper(existing.color) = '#2563EB'
)
GROUP BY users.id;

WITH unnamed AS (
    SELECT id,
           row_number() OVER (
               PARTITION BY user_id
               ORDER BY display_order, id
           ) AS color_number
    FROM todo_color_palettes
    WHERE label IS NULL OR btrim(label) = ''
)
UPDATE todo_color_palettes palette
SET label = '사용자 색상 ' || unnamed.color_number,
    updated_at = now()
FROM unnamed
WHERE palette.id = unnamed.id;

WITH ordered AS (
    SELECT id,
           row_number() OVER (
               PARTITION BY user_id
               ORDER BY CASE upper(color)
                            WHEN '#7B2336' THEN 0
                            WHEN '#2563EB' THEN 1
                            ELSE 2
                        END,
                        display_order,
                        id
           ) - 1 AS next_order
    FROM todo_color_palettes
)
UPDATE todo_color_palettes palette
SET display_order = ordered.next_order,
    updated_at = now()
FROM ordered
WHERE palette.id = ordered.id;

ALTER TABLE todo_color_palettes
    ALTER COLUMN label SET NOT NULL,
    DROP COLUMN built_in;

ALTER TABLE personal_todos DROP COLUMN note;
ALTER TABLE event_states DROP COLUMN note;
ALTER TABLE recurring_schedules DROP COLUMN note;
