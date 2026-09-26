import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  createLibraryTodo,
  createRecurringSchedule,
  createTodoColor,
  deleteRecurringSchedule,
  deleteTodo,
  deleteTodoColor,
  getCalendarItems,
  getCourses,
  getRecurringSchedules,
  getTodoColors,
  getTodoLibrary,
  moveCalendarItem,
  reorderLibraryItems,
  scheduleCalendarItem,
  updateCourseColor,
  updateImportedEvent,
  updateRecurringSchedule,
  updateTodo,
  updateTodoColor,
  type CalendarItem, type RecurringSchedule, type RecurringScheduleInput,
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
import { TodoLibrary } from '../dashboard/TodoLibrary';
import { RecurringSchedules } from '../dashboard/RecurringSchedules';
import { ItemContextMenu } from '../dashboard/ItemContextMenu';
import { ArchiveRestoreDialog } from '../dashboard/ArchiveRestoreDialog';
import { ConfirmDialog } from '../dashboard/ConfirmDialog';

interface SchedulerPageProps {
  mode: CalendarMode;
  onModeChange(mode: CalendarMode): void;
  weekStart?: string;
  onWeekStartChange?(weekStart: string): void;
}

export function SchedulerPage({ mode, onModeChange, weekStart: controlledWeekStart,
  onWeekStartChange }: SchedulerPageProps) {
  const [internalWeekStart, setInternalWeekStart] = useState(() =>
    startOfWeekKey(seoulDateKey(new Date().toISOString())));
  const weekStart = controlledWeekStart ?? internalWeekStart;
  const [items, setItems] = useState<CalendarItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedItem, setSelectedItem] = useState<CalendarItem | null>(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [palette, setPalette] = useState<TodoColor[]>(DEFAULT_TODO_PALETTE);
  const [todoLibrary, setTodoLibrary] = useState<CalendarItem[]>([]);
  const [recurringSchedules, setRecurringSchedules] = useState<RecurringSchedule[]>([]);
  const [drawer, setDrawer] = useState<'library' | 'recurring' | null>(null);
  const [libraryCreating, setLibraryCreating] = useState(false);
  const [contextMenu, setContextMenu] = useState<{ item: CalendarItem; x: number; y: number } | null>(null);
  const [restoreCandidate, setRestoreCandidate] = useState<CalendarItem | null>(null);
  const [deleteCandidate, setDeleteCandidate] = useState<CalendarItem | null>(null);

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
    let active = true;
    void Promise.all([getTodoLibrary(), getRecurringSchedules()]).then(([library, recurring]) => {
      if (!active) return;
      setTodoLibrary(library);
      setRecurringSchedules(recurring);
    }).catch(() => { if (active) setError('보관함과 반복 일정을 불러오지 못했어요.'); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (!selectedItem && !libraryCreating && drawer !== 'recurring') return undefined;
    let active = true;
    void Promise.all([getCourses(), getTodoColors()]).then(([nextCourses, nextPalette]) => {
      if (!active) return;
      setCourses(nextCourses);
      if (nextPalette.length > 0) setPalette(nextPalette);
    }).catch(() => {
      if (active) setError('상세 편집 정보를 모두 불러오지 못했어요.');
    });
    return () => { active = false; };
  }, [selectedItem?.id, selectedItem?.type, libraryCreating, drawer]);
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

  async function createArchivedTodo(input: TodoInput) {
    const created = await createLibraryTodo(input);
    setTodoLibrary((current) => [...current, created]);
    setLibraryCreating(false);
  }

  async function reorderLibrary(itemKeys: string[]) {
    const saved = await reorderLibraryItems(itemKeys.map((key, displayOrder) => {
      const separator = key.indexOf(':');
      return { type: key.slice(0, separator) as CalendarItem['type'], id: key.slice(separator + 1), displayOrder };
    }));
    setTodoLibrary(saved);
  }

  async function restoreArchivedTodo(date: string) {
    if (!restoreCandidate) return;
    try {
      const updated = await moveCalendarItem(restoreCandidate.type, restoreCandidate.id, {
        scheduledDate: date,
        displayOrder: unplannedCountForDate(items, date),
      });
      setTodoLibrary((current) => current.filter((item) => !sameItem(item, restoreCandidate)));
      setItems((current) => [...current.filter((item) => !sameItem(item, updated)), updated]);
      setRestoreCandidate(null);
      setDrawer(null);
      changeWeekStart(startOfWeekKey(date));
    } catch (cause) {
      setError('보관 해제 위치를 저장하지 못했어요. 다시 시도해 주세요.');
      throw cause;
    }
  }

  async function deleteArchivedTodo() {
    if (!deleteCandidate || deleteCandidate.type !== 'PERSONAL_TODO') return;
    try {
      await deleteTodo(deleteCandidate.id);
      setTodoLibrary((current) => current.filter((candidate) => !sameItem(candidate, deleteCandidate)));
      setDeleteCandidate(null);
      setContextMenu(null);
    } catch {
      setError('보관한 할 일을 삭제하지 못했어요. 다시 시도해 주세요.');
    }
  }

  async function addRecurring(input: RecurringScheduleInput) {
    const created = await createRecurringSchedule(input);
    setRecurringSchedules((current) => [...current, created]);
    await load();
  }

  async function changeRecurring(id: string, input: RecurringScheduleInput) {
    const updated = await updateRecurringSchedule(id, input);
    setRecurringSchedules((current) => current.map((schedule) => schedule.id === id ? updated : schedule));
    await load();
  }

  async function removeRecurring(id: string) {
    await deleteRecurringSchedule(id);
    setRecurringSchedules((current) => current.filter((schedule) => schedule.id !== id));
    await load();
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
    <CalendarWorkspaceHeader mode={mode} onModeChange={onModeChange}
      context={<WeekNavigator label={weekRangeLabel(weekDates[0], weekDates[6])}
        onPrevious={() => changeWeekStart(addDaysToDateKey(weekStart, -7))}
        onCurrent={() => changeWeekStart(startOfWeekKey(seoulDateKey(new Date().toISOString())))}
        onNext={() => changeWeekStart(addDaysToDateKey(weekStart, 7))} />}
      actions={<>
        <button className="workspace-utility-button" type="button" aria-expanded={drawer === 'library'}
          onClick={() => setDrawer((current) => current === 'library' ? null : 'library')}>
          보관함 {todoLibrary.length}
        </button>
        <button className="workspace-utility-button" type="button" aria-expanded={drawer === 'recurring'}
          onClick={() => setDrawer((current) => current === 'recurring' ? null : 'recurring')}>
          반복 일정
        </button>
      </>} />
    <WeeklyScheduler
      weekDates={weekDates}
      items={items}
      loading={loading}
      error={error}
      onSelectItem={setSelectedItem}
      onUpdatePlan={(item, plan) => void updatePlan(item, plan)} />
  </main>
  {drawer && <div className="calendar-drawer-backdrop" role="presentation"
    onMouseDown={(event) => { if (event.target === event.currentTarget) setDrawer(null); }}>
    <aside className="calendar-utility-drawer" role="dialog"
      aria-label={drawer === 'library' ? '보관함' : '반복 일정'}>
      <button className="calendar-drawer-close" type="button" aria-label="패널 닫기"
        onClick={() => setDrawer(null)}>닫기 ×</button>
      {drawer === 'library' ? <TodoLibrary items={todoLibrary}
        onCreateTodo={() => setLibraryCreating(true)}
        onSelectItem={(item) => { setSelectedItem(item); setDrawer(null); }}
        onMove={() => undefined} onReorderItems={reorderLibrary}
        onContextMenu={(item, x, y) => setContextMenu({ item, x, y })} />
        : <RecurringSchedules schedules={recurringSchedules} onCreate={addRecurring}
          onUpdate={changeRecurring} onDelete={removeRecurring}
          palette={palette} onAddColor={addPaletteColor} onUpdateColor={changePaletteColor}
          onDeleteColor={removePaletteColor} />}
    </aside>
  </div>}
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
  {libraryCreating && <WeeklyItemDialog label="보관함 새 할 일" onClose={() => setLibraryCreating(false)}>
    <TodoEditor selectedDate={seoulDateKey(new Date().toISOString())} courses={courses} palette={palette}
      onAddColor={addPaletteColor} onUpdateColor={changePaletteColor} onDeleteColor={removePaletteColor}
      onSave={createArchivedTodo} onClose={() => setLibraryCreating(false)} />
  </WeeklyItemDialog>}
  {contextMenu && <ItemContextMenu {...contextMenu} onClose={() => setContextMenu(null)}
    onArchive={() => undefined}
    onRestore={(item) => { setContextMenu(null); setRestoreCandidate(item); }}
    onRequestDelete={(item) => { setContextMenu(null); setDeleteCandidate(item); }} />}
  {restoreCandidate && <ArchiveRestoreDialog item={restoreCandidate}
    initialDate={seoulDateKey(new Date().toISOString())}
    onCancel={() => setRestoreCandidate(null)} onConfirm={restoreArchivedTodo} />}
  <ConfirmDialog open={deleteCandidate !== null} title="할 일 삭제 확인"
    message={deleteCandidate ? `${deleteCandidate.title} 항목은 삭제하면 복구할 수 없습니다.` : ''}
    onCancel={() => setDeleteCandidate(null)} onConfirm={() => void deleteArchivedTodo()} />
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
