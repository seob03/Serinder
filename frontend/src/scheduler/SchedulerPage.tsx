import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  createTodoColor,
  deleteTodo,
  deleteTodoColor,
  getCalendarItems,
  getCourses,
  getTodoColors,
  moveCalendarItem,
  scheduleCalendarItem,
  updateCourseColor,
  updateImportedEvent,
  updateTodo,
  updateTodoColor,
  type CalendarItem,
  type Course,
  type ScheduleInput,
  type TodoColor,
  type TodoInput,
} from '../api/calendar';
import { addDaysToDateKey, seoulDateKey, seoulMidnight, startOfWeekKey } from '../dashboard/calendarDates';
import { ItemDetail } from '../dashboard/ItemDetail';
import { WeeklyItemDialog } from '../dashboard/WeeklyItemDialog';
import { DEFAULT_TODO_PALETTE, TodoEditor } from '../todos/TodoEditor';
import { WeeklyScheduler } from './WeeklyScheduler';
import type { CalendarMode } from '../dashboard/CalendarModeTabs';
import { CalendarWorkspaceHeader } from '../dashboard/CalendarWorkspaceHeader';
import { WeekNavigator } from '../dashboard/WeekNavigator';
import { weekRangeLabel } from '../dashboard/weekRangeLabel';

interface SchedulerPageProps {
  mode: CalendarMode;
  onModeChange(mode: CalendarMode): void;
  weekStart?: string;
  onWeekStartChange?(weekStart: string): void;
  railControl?: ReactNode;
}

export function SchedulerPage({ mode, onModeChange, weekStart: controlledWeekStart,
  onWeekStartChange, railControl }: SchedulerPageProps) {
  const [internalWeekStart, setInternalWeekStart] = useState(() =>
    startOfWeekKey(seoulDateKey(new Date().toISOString())));
  const weekStart = controlledWeekStart ?? internalWeekStart;
  const [items, setItems] = useState<CalendarItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedItem, setSelectedItem] = useState<CalendarItem | null>(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [palette, setPalette] = useState<TodoColor[]>(DEFAULT_TODO_PALETTE);

  const load = useCallback(async (isActive: () => boolean = () => true) => {
    if (isActive()) {
      setLoading(true);
      setError('');
    }
    try {
      const from = seoulMidnight(weekStart);
      const to = seoulMidnight(addDaysToDateKey(weekStart, 7));
      const nextItems = await getCalendarItems(from, to);
      if (isActive()) setItems(nextItems);
    } catch {
      if (isActive()) setError('시간표를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.');
    } finally {
      if (isActive()) setLoading(false);
    }
  }, [weekStart]);

  useEffect(() => {
    let active = true;
    void load(() => active);
    return () => { active = false; };
  }, [load]);
  useEffect(() => {
    if (!selectedItem) return undefined;
    let active = true;
    void Promise.all([getCourses(), getTodoColors()]).then(([nextCourses, nextPalette]) => {
      if (!active) return;
      setCourses(nextCourses);
      if (nextPalette.length > 0) setPalette(nextPalette);
    }).catch(() => {
      if (active) setError('상세 편집 정보를 모두 불러오지 못했어요.');
    });
    return () => { active = false; };
  }, [selectedItem?.id, selectedItem?.type]);
  const weekDates = useMemo(() => Array.from({ length: 7 }, (_, index) =>
    addDaysToDateKey(weekStart, index)), [weekStart]);

  async function updatePlan(item: CalendarItem, plan: ScheduleInput) {
    const previous = items;
    const scheduledDate = plan.plannedStartAt ? seoulDateKey(plan.plannedStartAt) : item.scheduledDate;
    setItems((current) => current.map((entry) => sameItem(entry, item)
      ? { ...entry, ...plan, scheduledDate } : entry));
    try {
      const updated = await scheduleCalendarItem(item.type, item.id, plan);
      setItems((current) => current.some((entry) => sameItem(entry, item))
        ? current.map((entry) => sameItem(entry, item) ? updated : entry)
        : [...current, updated]);
    } catch {
      setItems(previous);
      setError('계획 시간을 저장하지 못했어요. 다시 시도해 주세요.');
    }
  }

  async function saveSelectedTodo(input: TodoInput, placementDate?: string) {
    if (!selectedItem || selectedItem.type !== 'PERSONAL_TODO') return;
    const originalPlacementDate = itemPlacementDate(selectedItem);
    const placementChanged = placementDate !== undefined && placementDate !== originalPlacementDate;
    try {
      let updated = await updateTodo(selectedItem.id, input);
      if (placementChanged) {
        if (selectedItem.plannedStartAt && selectedItem.plannedEndAt) {
          updated = await scheduleCalendarItem(selectedItem.type, selectedItem.id, {
            plannedStartAt: null, plannedEndAt: null,
          });
        }
        updated = await moveCalendarItem(selectedItem.type, selectedItem.id, {
          scheduledDate: placementDate!,
          displayOrder: unplannedCountForDate(items, placementDate!),
        });
      }
      setItems((current) => current.map((entry) => sameItem(entry, selectedItem) ? updated : entry));
      setSelectedItem(null);
      await load();
    } catch (cause) {
      setError('할 일 변경을 저장하지 못했어요. 다시 시도해 주세요.');
      throw cause;
    }
  }

  async function removeSelectedTodo() {
    if (!selectedItem || selectedItem.type !== 'PERSONAL_TODO') return;
    await deleteTodo(selectedItem.id);
    setItems((current) => current.filter((entry) => !sameItem(entry, selectedItem)));
    setSelectedItem(null);
  }

  async function addPaletteColor(label: string, color: string) {
    const created = await createTodoColor(label, color);
    setPalette((current) => [...current, created].sort((a, b) => a.displayOrder - b.displayOrder));
  }

  async function changePaletteColor(id: string, label: string, color: string) {
    const updated = await updateTodoColor(id, label, color);
    setPalette((current) => current.map((entry) => entry.id === id ? updated : entry));
  }

  async function removePaletteColor(id: string) {
    await deleteTodoColor(id);
    setPalette((current) => current.filter((entry) => entry.id !== id));
  }

  async function toggleImportedImportance(item: CalendarItem, important: boolean) {
    const updated = await updateImportedEvent(item.id, { important });
    setItems((current) => current.map((entry) => sameItem(entry, item) ? updated : entry));
    setSelectedItem(updated);
  }

  async function changeCourseColor(courseId: string, color: string) {
    await updateCourseColor(courseId, color);
    setItems((current) => current.map((entry) => entry.courseId === courseId ? { ...entry, color } : entry));
    setSelectedItem((current) => current?.courseId === courseId ? { ...current, color } : current);
  }

  function changeWeekStart(next: string) {
    if (controlledWeekStart === undefined) setInternalWeekStart(next);
    onWeekStartChange?.(next);
  }

  return <><main className="scheduler-page">
    <CalendarWorkspaceHeader mode={mode} onModeChange={onModeChange} railControl={railControl}
      context={<WeekNavigator label={weekRangeLabel(weekDates[0], weekDates[6])}
        onPrevious={() => changeWeekStart(addDaysToDateKey(weekStart, -7))}
        onCurrent={() => changeWeekStart(startOfWeekKey(seoulDateKey(new Date().toISOString())))}
        onNext={() => changeWeekStart(addDaysToDateKey(weekStart, 7))} />} />
    <WeeklyScheduler
      weekDates={weekDates}
      items={items}
      loading={loading}
      error={error}
      onSelectItem={setSelectedItem}
      onUpdatePlan={(item, plan) => void updatePlan(item, plan)} />
  </main>
  {selectedItem && <WeeklyItemDialog label="시간표 할 일 상세보기" onClose={() => setSelectedItem(null)}>
    {selectedItem.type === 'PERSONAL_TODO' ? <TodoEditor
      item={selectedItem} selectedDate={itemPlacementDate(selectedItem)} courses={courses} palette={palette}
      placement={{ date: itemPlacementDate(selectedItem), plannedStartAt: selectedItem.plannedStartAt,
        plannedEndAt: selectedItem.plannedEndAt }}
      onAddColor={addPaletteColor} onUpdateColor={changePaletteColor} onDeleteColor={removePaletteColor}
      onSave={saveSelectedTodo} onDelete={removeSelectedTodo} onClose={() => setSelectedItem(null)} />
      : <ItemDetail item={selectedItem} onToggleImportant={toggleImportedImportance}
        onChangeCourseColor={changeCourseColor} palette={palette}
        onAddColor={addPaletteColor} onUpdateColor={changePaletteColor} onDeleteColor={removePaletteColor}
        onClose={() => setSelectedItem(null)} />}
  </WeeklyItemDialog>}
  </>;
}

function sameItem(a: CalendarItem, b: CalendarItem) {
  return a.type === b.type && a.id === b.id;
}

function itemPlacementDate(item: CalendarItem) {
  return item.scheduledDate ?? seoulDateKey(item.plannedStartAt ?? item.startsAt);
}

function unplannedCountForDate(items: CalendarItem[], date: string) {
  return items.filter((item) => !item.inLibrary && !item.plannedStartAt && !item.plannedEndAt
    && itemPlacementDate(item) === date).length;
}
