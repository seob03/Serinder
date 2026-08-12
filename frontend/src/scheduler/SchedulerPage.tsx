import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  createTodoFolder,
  deleteTodoFolder,
  getCalendarItems,
  getTodoFolders,
  getTodoLibrary,
  moveCalendarItem,
  reorderLibraryItems,
  reorderTodoFolders,
  scheduleCalendarItem,
  updateTodoFolder,
  type CalendarItem,
  type ScheduleInput,
  type TodoFolder,
} from '../api/calendar';
import { addDaysToDateKey, seoulDateKey, seoulMidnight, startOfWeekKey } from '../dashboard/CalendarBoard';
import { WeeklyScheduler } from './WeeklyScheduler';
import { TodoLibrary } from '../dashboard/TodoLibrary';
import type { CalendarMode } from '../dashboard/CalendarModeTabs';

interface SchedulerPageProps {
  mode: CalendarMode;
  onModeChange(mode: CalendarMode): void;
  weekStart?: string;
  onWeekStartChange?(weekStart: string): void;
  onCreateLibraryTodo?(): void;
  onSelectLibraryTodo?(item: CalendarItem): void;
}

export function SchedulerPage({ mode, onModeChange, weekStart: controlledWeekStart,
  onWeekStartChange, onCreateLibraryTodo, onSelectLibraryTodo }: SchedulerPageProps) {
  const [internalWeekStart, setInternalWeekStart] = useState(() =>
    startOfWeekKey(seoulDateKey(new Date().toISOString())));
  const weekStart = controlledWeekStart ?? internalWeekStart;
  const [items, setItems] = useState<CalendarItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [library, setLibrary] = useState<CalendarItem[]>([]);
  const [folders, setFolders] = useState<TodoFolder[]>([]);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const from = seoulMidnight(weekStart);
      const to = seoulMidnight(addDaysToDateKey(weekStart, 7));
      setItems(await getCalendarItems(from, to));
    } catch {
      setError('시간표를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.');
    } finally {
      setLoading(false);
    }
  }, [weekStart]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    void Promise.all([getTodoLibrary(), getTodoFolders()]).then(([loadedLibrary, loadedFolders]) => {
      setLibrary(loadedLibrary);
      setFolders(loadedFolders);
    }).catch(() => setError('보관함을 불러오지 못했어요.'));
  }, []);

  const weekDates = useMemo(() => Array.from({ length: 7 }, (_, index) =>
    addDaysToDateKey(weekStart, index)), [weekStart]);

  async function updatePlan(item: CalendarItem, plan: ScheduleInput) {
    const previous = items;
    const scheduledDate = plan.plannedStartAt ? seoulDateKey(plan.plannedStartAt) : item.scheduledDate;
    setItems((current) => current.map((entry) => sameItem(entry, item)
      ? { ...entry, ...plan, scheduledDate } : entry));
    try {
      let schedulable = item;
      if (item.inLibrary && plan.plannedStartAt) {
        schedulable = await moveCalendarItem(item.type, item.id, {
          scheduledDate: seoulDateKey(plan.plannedStartAt), folderId: null, displayOrder: items.length,
        });
        setLibrary((current) => current.filter((entry) => !sameItem(entry, item)));
      }
      const updated = await scheduleCalendarItem(schedulable.type, schedulable.id, plan);
      setItems((current) => current.map((entry) => sameItem(entry, item) ? updated : entry));
      if (item.inLibrary) setItems((current) => [...current.filter((entry) => !sameItem(entry, item)), updated]);
    } catch {
      setItems(previous);
      setError('계획 시간을 저장하지 못했어요. 다시 시도해 주세요.');
    }
  }

  async function moveLibraryItem(key: string, folderId: string | null, displayOrder: number) {
    const parsed = parseItemKey(key);
    if (!parsed) return;
    const updated = await moveCalendarItem(parsed.type, parsed.id, { scheduledDate: null, folderId, displayOrder });
    setLibrary((current) => current.map((item) => sameItem(item, updated) ? updated : item));
  }

  async function reorderLibrary(folderId: string | null, keys: string[]) {
    const payload = keys.map((key, displayOrder) => ({ ...parseItemKey(key)!, displayOrder }))
      .filter((item) => item.type && item.id);
    setLibrary(await reorderLibraryItems(folderId, payload));
  }

  function changeWeekStart(next: string) {
    if (controlledWeekStart === undefined) setInternalWeekStart(next);
    onWeekStartChange?.(next);
  }

  return <main className="scheduler-page">
    <WeeklyScheduler
      weekDates={weekDates}
      items={[...items.filter((item) => !item.inLibrary), ...library]}
      loading={loading}
      error={error}
      mode={mode}
      onModeChange={onModeChange}
      librarySlot={<div className="scheduler-library">
        <TodoLibrary folders={folders} items={library}
          onCreateTodo={() => onCreateLibraryTodo?.()} onSelectItem={(item) => onSelectLibraryTodo?.(item)}
          onCreateFolder={async (name) => {
            const created = await createTodoFolder(name);
            setFolders((current) => [...current, created]);
          }}
          onUpdateFolder={async (id, patch) => {
            const updated = await updateTodoFolder(id, patch);
            setFolders((current) => current.map((folder) => folder.id === id ? updated : folder));
          }}
          onDeleteFolder={async (id) => {
            await deleteTodoFolder(id);
            setFolders((current) => current.filter((folder) => folder.id !== id));
          }}
          onMove={moveLibraryItem} onReorderItems={reorderLibrary}
          onReorderFolders={async (ids) => {
            await reorderTodoFolders(ids);
            setFolders((current) => ids.map((id, index) => ({
              ...current.find((folder) => folder.id === id)!, displayOrder: index,
            })));
          }} />
      </div>}
      onPreviousWeek={() => changeWeekStart(addDaysToDateKey(weekStart, -7))}
      onCurrentWeek={() => changeWeekStart(startOfWeekKey(seoulDateKey(new Date().toISOString())))}
      onNextWeek={() => changeWeekStart(addDaysToDateKey(weekStart, 7))}
      onUpdatePlan={(item, plan) => void updatePlan(item, plan)} />
  </main>;
}

function sameItem(a: CalendarItem, b: CalendarItem) {
  return a.type === b.type && a.id === b.id;
}

function parseItemKey(key: string) {
  const [type, ...idParts] = key.split(':');
  if ((type !== 'IMPORTED_EVENT' && type !== 'PERSONAL_TODO') || idParts.length === 0) return null;
  return { type: type as CalendarItem['type'], id: idParts.join(':') };
}
