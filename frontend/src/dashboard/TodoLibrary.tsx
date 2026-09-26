import { useState, type CSSProperties, type DragEvent } from 'react';
import type { CalendarItem } from '../api/calendar';
import { CALENDAR_DRAG_TYPE, calendarItemKey } from '../todos/todoScheduling';
import { useCardAsDragPreview } from './dragPreview';
import { ImportantBadge } from './DayTodoList';
import { OverflowTitle } from './OverflowTitle';
import { deadlineLabel } from './deadline';
import { seoulDateKey } from './calendarDates';
import { visibleCourseName } from './courseLabel';

interface TodoLibraryProps {
  items: CalendarItem[];
  onCreateTodo(): void;
  onSelectItem(item: CalendarItem): void;
  onMove(itemKey: string, displayOrder: number): Promise<void> | void;
  onReorderItems?(itemKeys: string[]): Promise<void> | void;
  onContextMenu?(item: CalendarItem, x: number, y: number): void;
}

export function TodoLibrary({ items, onCreateTodo, onSelectItem, onMove, onReorderItems,
  onContextMenu }: TodoLibraryProps) {
  const ordered = [...items].sort((left, right) => left.displayOrder - right.displayOrder);
  const [draggedKey, setDraggedKey] = useState<string | null>(null);
  const [targetIndex, setTargetIndex] = useState<number | null>(null);

  async function drop(event: DragEvent, index: number) {
    event.preventDefault();
    const source = event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKey;
    if (!source) return;
    const nextKeys = ordered.filter((item) => calendarItemKey(item) !== source).map(calendarItemKey);
    const sourceIndex = ordered.findIndex((item) => calendarItemKey(item) === source);
    const normalized = Math.max(0, Math.min(nextKeys.length,
      sourceIndex >= 0 && sourceIndex < index ? index - 1 : index));
    nextKeys.splice(normalized, 0, source);
    setDraggedKey(null);
    setTargetIndex(null);
    if (sourceIndex >= 0 && onReorderItems) await onReorderItems(nextKeys);
    else await onMove(source, normalized);
  }

  return <section className="todo-library-flat" aria-labelledby="todo-library-title">
    <div className="todo-library-drawer-heading">
      <div><p>ARCHIVE</p><h2 id="todo-library-title">보관함</h2></div>
      <span>{ordered.length}</span>
    </div>
    <button className="library-add-card" type="button" aria-label="보관함 Todo 추가하기"
      onClick={onCreateTodo}><span aria-hidden="true">＋</span><span>새 Todo</span></button>
    {ordered.length === 0
      ? <p className="todo-library-empty">보관한 Todo가 없습니다.</p>
      : <ul className="sidebar-todo-list todo-library-flat-list" onDragOver={(event) => event.preventDefault()}>
        {ordered.map((item, index) => {
          const key = calendarItemKey(item);
          const deadline = deadlineLabel(item.endsAt, seoulDateKey(new Date().toISOString()), item.allDay);
          const courseName = visibleCourseName(item);
          return <li key={key} draggable aria-label={item.title} data-library-card="true"
            className={draggedKey === key ? 'is-drag-source' : ''}
            style={{ '--item-color': item.color } as CSSProperties}
            onContextMenu={(event) => {
              event.preventDefault();
              onContextMenu?.(item, event.clientX, event.clientY);
            }}
            onDragStart={(event) => {
              useCardAsDragPreview(event, 'todo-library-flat-list');
              event.dataTransfer.effectAllowed = 'move';
              event.dataTransfer.setData(CALENDAR_DRAG_TYPE, key);
              setDraggedKey(key);
              setTargetIndex(index);
            }}
            onDragEnd={() => { setDraggedKey(null); setTargetIndex(null); }}
            onDragEnter={(event) => {
              event.preventDefault();
              const bounds = event.currentTarget.getBoundingClientRect();
              setTargetIndex(index + (event.clientY > bounds.top + bounds.height / 2 ? 1 : 0));
            }}
            onDrop={(event) => {
              const sourceIndex = ordered.findIndex((candidate) => calendarItemKey(candidate)
                === (event.dataTransfer.getData(CALENDAR_DRAG_TYPE) || draggedKey));
              void drop(event, index + (sourceIndex >= 0 && sourceIndex < index ? 1 : 0));
            }}>
            {targetIndex === index && draggedKey && <span className="library-insertion-line" aria-hidden="true" />}
            <button type="button" aria-label={`${item.title} 할 일 열기`} onClick={() => onSelectItem(item)}>
              <span className="library-drag-hint" aria-hidden="true">⠿</span>
              <span className="library-todo-content">
                <span className="todo-card-leading">
                  {courseName && <small className="course-name">{courseName}</small>}
                  <OverflowTitle text={item.title} />
                </span>
                {(deadline || item.important) && <span className="todo-card-meta">
                  {deadline && <small className="deadline-status">{deadline}</small>}
                  {item.important && <ImportantBadge />}
                </span>}
              </span>
            </button>
          </li>;
        })}
        {targetIndex === ordered.length && draggedKey && <li className="library-insertion-line is-last" aria-hidden="true" />}
      </ul>}
  </section>;
}
