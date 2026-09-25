import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  createLibraryTodo, createRecurringSchedule, createTodo, createTodoColor,
  deleteRecurringSchedule, deleteTodo, deleteTodoColor,
  getCalendarItems, getCourses, getRecurringSchedules,
  getTodoColors, getTodoLibrary, reorderCalendarItems, reorderLibraryItems,
  moveCalendarItem, updateCourseColor, updateImportedEvent,
  updateRecurringSchedule, updateTodo, updateTodoColor,
  type CalendarItem, type Course, type RecurringSchedule,
  type RecurringScheduleInput, type TodoColor, type TodoInput,
} from '../api/calendar';
import { TodoEditor } from '../todos/TodoEditor';
import { CALENDAR_DRAG_TYPE, reorderForDateAt, sortItemsForDate } from '../todos/todoScheduling';
import {
  addDaysToDateKey, CalendarBoard, itemsForDate, localDateKey, seoulDateKey,
  seoulMidnight, startOfWeekKey,
} from './CalendarBoard';
import { ItemDetail } from './ItemDetail';
import { TodoLibrary } from './TodoLibrary';
import { RecurringSchedules } from './RecurringSchedules';
import { TodayPanel } from './TodayPanel';
import { WeekBoard } from './WeekBoard';
import { WeeklyItemDialog } from './WeeklyItemDialog';
import { ItemContextMenu } from './ItemContextMenu';
import { ConfirmDialog } from './ConfirmDialog';
import { type CalendarMode } from './CalendarModeTabs';
import { CalendarWorkspaceHeader } from './CalendarWorkspaceHeader';
import { WeekNavigator } from './WeekNavigator';
import { weekRangeLabel } from './weekRangeLabel';

interface DashboardPageProps {
  mode?: 'month' | 'week';
  onModeChange?(mode: CalendarMode): void;
  weekStart?: string;
  onWeekStartChange?(weekStart: string): void;
  railControl?: ReactNode;
}

export function DashboardPage({ mode, onModeChange, weekStart: controlledWeekStart,
  onWeekStartChange, railControl }: DashboardPageProps = {}) {
  const today = useMemo(() => new Date(), []);
  const todayKey = useMemo(() => seoulDateKey(today.toISOString()), [today]);
  const [month, setMonth] = useState(() => dateFromKey(`${todayKey.slice(0, 7)}-01`));
  const [internalCalendarView, setInternalCalendarView] = useState<'month' | 'week'>('month');
  const calendarView = mode ?? internalCalendarView;
  const [internalWeekStart, setInternalWeekStart] = useState(() => startOfWeekKey(todayKey));
  const weekStart = controlledWeekStart ?? internalWeekStart;
  const [selectedDate, setSelectedDate] = useState(todayKey);
  const [courses, setCourses] = useState<Course[]>([]);
  const [palette, setPalette] = useState<TodoColor[]>([]);
  const [items, setItems] = useState<CalendarItem[]>([]);
  const [todoLibrary, setTodoLibrary] = useState<CalendarItem[]>([]);
  const [recurringSchedules, setRecurringSchedules] = useState<RecurringSchedule[]>([]);
  const [dataRevision, setDataRevision] = useState(0);
  const [drawer, setDrawer] = useState<'library' | 'recurring' | null>(null);
  const [compactCalendar, setCompactCalendar] = useState(() => window.innerWidth <= 900);
  useEffect(() => {
    const update = () => setCompactCalendar(window.innerWidth <= 900);
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, []);
  const [dayPanelOpen, setDayPanelOpen] = useState(() => window.innerWidth > 900);
  const [selectedItem, setSelectedItem] = useState<CalendarItem | null>(null);
  const [creating, setCreating] = useState(false);
  const [libraryCreating, setLibraryCreating] = useState(false);
  const [contextMenu, setContextMenu] = useState<{ item: CalendarItem; x: number; y: number } | null>(null);
  const [deleteCandidate, setDeleteCandidate] = useState<CalendarItem | null>(null);
  const [error, setError] = useState('');
  const weeklyDialogWasOpen = useRef(false);
  const placementSequence = useRef(new Map<string, number>());
  const calendarCache = useRef(new Map<string, CalendarItem[]>());
  const calendarCacheGeneration = useRef(0);

  useEffect(() => {
    let active = true;
    getTodoColors().then((loaded) => { if (active) setPalette(loaded); })
      .catch(() => { if (active) setError('색상 팔레트를 불러오지 못했습니다.'); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const open = calendarView === 'week' && (creating || selectedItem !== null);
    if (weeklyDialogWasOpen.current && !open) {
      const label = weeklyAddLabel(selectedDate);
      Array.from(document.querySelectorAll<HTMLElement>('[aria-label]'))
        .find((element) => element.getAttribute('aria-label') === label)?.focus();
    }
    weeklyDialogWasOpen.current = open;
  }, [calendarView, creating, selectedDate, selectedItem]);

  useEffect(() => {
    let active = true;
    getCourses().then((loaded) => {
      if (!active) return;
      setCourses(loaded);
    }).catch(() => { if (active) setError('강좌 정보를 불러오지 못했습니다.'); });
    return () => { active = false; };
  }, [dataRevision]);

  useEffect(() => {
    let active = true;
    getTodoLibrary().then((loaded) => { if (active) setTodoLibrary(loaded); })
      .catch(() => { if (active) setError('Todo 목록을 불러오지 못했습니다.'); });
    return () => { active = false; };
  }, [dataRevision]);

  useEffect(() => {
    let active = true;
    getRecurringSchedules().then((loaded) => { if (active) setRecurringSchedules(loaded); })
      .catch(() => { if (active) setError('반복 일정을 불러오지 못했습니다.'); });
    return () => { active = false; };
  }, [dataRevision]);

  useEffect(() => {
    let active = true;
    const range = calendarRange(calendarView, month, weekStart);
    const cacheGeneration = calendarCacheGeneration.current;
    const cacheKey = rangeKey(cacheGeneration, range);
    const cached = calendarCache.current.get(cacheKey);
    if (cached) setItems(cached);

    getCalendarItems(seoulMidnight(range.from), seoulMidnight(range.to)).then((loaded) => {
      calendarCache.current.set(cacheKey, loaded);
      if (active) setItems(loaded);
      adjacentCalendarRanges(calendarView, month, weekStart).forEach((adjacent) => {
        const adjacentKey = rangeKey(cacheGeneration, adjacent);
        if (calendarCache.current.has(adjacentKey)) return;
        void getCalendarItems(seoulMidnight(adjacent.from), seoulMidnight(adjacent.to))
          .then((prefetched) => calendarCache.current.set(adjacentKey, prefetched))
          .catch(() => undefined);
      });
    }).catch(() => { if (active) setError('일정을 불러오지 못했습니다.'); });
    return () => { active = false; };
  }, [calendarView, dataRevision, month, weekStart]);

  const dayItems = itemsForDate(items, selectedDate);

  function invalidateCalendarCache() {
    calendarCacheGeneration.current += 1;
    calendarCache.current.clear();
  }

  function changeCalendarMode(next: CalendarMode) {
    if (next !== calendarView) clearTransientPanels();
    onModeChange?.(next);
    if (next !== 'placement' && mode === undefined) setInternalCalendarView(next);
  }

  function changeWeekStart(next: string | ((current: string) => string)) {
    const resolved = typeof next === 'function' ? next(weekStart) : next;
    if (controlledWeekStart === undefined) setInternalWeekStart(resolved);
    onWeekStartChange?.(resolved);
  }

  function replaceItem(updated: CalendarItem) {
    invalidateCalendarCache();
    setItems((current) => upsertExisting(current, updated));
    setTodoLibrary((current) => upsertExisting(current, updated));
    setSelectedItem((current) => current?.id === updated.id && current.type === updated.type ? updated : current);
  }

  function replaceItemPreservingPosition(updated: CalendarItem) {
    invalidateCalendarCache();
    const merge = (current: CalendarItem[]) => current.map((candidate) =>
      sameItem(candidate, updated) ? preserveCalendarPosition(candidate, updated) : candidate);
    setItems(merge);
    setTodoLibrary(merge);
    setSelectedItem((current) => current && sameItem(current, updated)
      ? preserveCalendarPosition(current, updated)
      : current);
  }

  async function toggleCompletion(item: CalendarItem) {
    const completed = !item.completed;
    setError('');
    replaceItem({ ...item, completed });
    try {
      const updated = item.type === 'IMPORTED_EVENT'
        ? await updateImportedEvent(item.id, { completed })
        : await updateTodo(item.id, { completed });
      replaceItemPreservingPosition(updated);
    } catch {
      replaceItemPreservingPosition(item);
      setError('완료 상태를 저장하지 못했습니다. 다시 시도해 주세요.');
    }
  }

  async function saveTodo(input: TodoInput) {
    invalidateCalendarCache();
    if (libraryCreating) {
      const created = await createLibraryTodo(input);
      setTodoLibrary((current) => upsert(current, created));
      setLibraryCreating(false);
      return;
    }
    if (selectedItem?.type === 'PERSONAL_TODO') {
      replaceItem(await updateTodo(selectedItem.id, input));
    } else {
      const created = await createTodo(input);
      setItems((current) => [...current, created]);
      const createdDate = seoulDateKey(created.startsAt);
      setSelectedDate(createdDate);
      if (calendarView === 'month') setMonth(dateFromKey(`${createdDate.slice(0, 7)}-01`));
      setSelectedItem(null);
    }
    setCreating(false);
    if (calendarView === 'week') setSelectedItem(null);
  }

  async function removeTodo() {
    if (!selectedItem || selectedItem.type !== 'PERSONAL_TODO') return;
    await deleteTodo(selectedItem.id);
    invalidateCalendarCache();
    setItems((current) => current.filter((item) => item.id !== selectedItem.id));
    setTodoLibrary((current) => current.filter((item) => item.id !== selectedItem.id));
    setSelectedItem(null);
  }

  function beginLibraryTodo() {
    setSelectedItem(null);
    setCreating(false);
    setLibraryCreating(true);
  }

  async function addRecurring(input: RecurringScheduleInput) {
    try {
      const created = await createRecurringSchedule(input);
      setRecurringSchedules((current) => [...current, created]);
      reloadCalendarData();
    } catch {
      setError('반복 일정을 만들지 못했습니다.');
      throw new Error('create recurring failed');
    }
  }

  async function changeRecurring(id: string, input: RecurringScheduleInput) {
    try {
      const updated = await updateRecurringSchedule(id, input);
      setRecurringSchedules((current) => current.map((schedule) => schedule.id === id ? updated : schedule));
      reloadCalendarData();
    } catch {
      setError('반복 일정 변경을 저장하지 못했습니다.');
      throw new Error('update recurring failed');
    }
  }

  async function removeRecurring(id: string) {
    try {
      await deleteRecurringSchedule(id);
      setRecurringSchedules((current) => current.filter((schedule) => schedule.id !== id));
      reloadCalendarData();
    } catch {
      setError('반복 일정을 삭제하지 못했습니다.');
      throw new Error('delete recurring failed');
    }
  }

  async function moveDroppedTodo(itemKey: string, date: string) {
    const item = findItem([...items, ...todoLibrary], itemKey);
    if (!item) return;
    await moveItem(item, { scheduledDate: date, displayOrder: itemsForDate(items, date).length });
  }

  async function moveToLibrary(itemKey: string, displayOrder: number) {
    const item = findItem([...items, ...todoLibrary], itemKey);
    if (!item) return;
    await moveItem(item, { scheduledDate: null, displayOrder });
  }

  async function reorderLibrary(itemKeys: string[]) {
    const beforeItems = items;
    const beforeLibrary = todoLibrary;
    const available = [...items, ...todoLibrary];
    const reordered = itemKeys.flatMap((itemKey, displayOrder) => {
      const item = findItem(available, itemKey);
      return item ? [{
        ...item,
        scheduledDate: null,
        inLibrary: true,
        userModified: true,
        displayOrder,
      }] : [];
    });
    const reorderedKeys = new Set(reordered.map((item) => `${item.type}:${item.id}`));
    invalidateCalendarCache();
    setItems((current) => current.filter((item) => !reorderedKeys.has(`${item.type}:${item.id}`)));
    setTodoLibrary((current) => [
      ...current.filter((item) => !reorderedKeys.has(`${item.type}:${item.id}`)),
      ...reordered,
    ]);
    try {
      const saved = await reorderLibraryItems(itemKeys.map((itemKey, displayOrder) => {
        const separator = itemKey.indexOf(':');
        return {
          type: itemKey.slice(0, separator) as CalendarItem['type'],
          id: itemKey.slice(separator + 1),
          displayOrder,
        };
      }));
      const savedKeys = new Set(saved.map((item) => `${item.type}:${item.id}`));
      setItems((current) => current.filter((item) => !savedKeys.has(`${item.type}:${item.id}`)));
      setTodoLibrary(saved);
    } catch {
      setItems(beforeItems);
      setTodoLibrary(beforeLibrary);
      setError('보관함 순서를 저장하지 못했습니다. 이전 순서로 되돌렸습니다.');
    }
  }

  async function moveItem(
    item: CalendarItem,
    placement: { scheduledDate: string | null; displayOrder: number },
  ) {
    const key = `${item.type}:${item.id}`;
    const sequence = (placementSequence.current.get(key) ?? 0) + 1;
    placementSequence.current.set(key, sequence);
    const beforeItems = items;
    const beforeLibrary = todoLibrary;
    const optimistic = placement.scheduledDate === null
      ? { ...item, scheduledDate: null, inLibrary: true, userModified: true,
        displayOrder: placement.displayOrder }
      : { ...item, scheduledDate: placement.scheduledDate, inLibrary: false, userModified: true,
        displayOrder: placement.displayOrder,
        startsAt: moveInstantToDate(item.startsAt, placement.scheduledDate, item.allDay) };
    placeInCollections(optimistic);
    try {
      const updated = await moveCalendarItem(item.type, item.id, placement);
      if (placementSequence.current.get(key) === sequence) placeInCollections(updated);
    } catch {
      if (placementSequence.current.get(key) === sequence) {
        setItems(beforeItems);
        setTodoLibrary(beforeLibrary);
        setError('일정 위치를 저장하지 못했습니다. 이전 위치로 되돌렸습니다.');
      }
    }
  }

  function placeInCollections(updated: CalendarItem) {
    invalidateCalendarCache();
    if (updated.inLibrary) {
      setItems((current) => current.filter((item) => !sameItem(item, updated)));
      setTodoLibrary((current) => upsert(current, updated));
    } else {
      setTodoLibrary((current) => current.filter((item) => !sameItem(item, updated)));
      setItems((current) => upsert(current, updated));
    }
    setSelectedItem((current) => current && sameItem(current, updated) ? updated : current);
  }

  async function reorderDay(
    draggedKey: string, date: string, renderedInsertionIndex: number,
  ) {
    const dragged = findItem(items, draggedKey);
    if (!dragged) return;
    const targetItems = itemsForDate(items, date);
    if (!targetItems.some((item) => sameItem(item, dragged))) {
      const withoutDragged = sortItemsForDate(targetItems, date);
      const insertionIndex = Math.max(0, Math.min(withoutDragged.length, renderedInsertionIndex));
      await moveItem(dragged, { scheduledDate: date, displayOrder: insertionIndex });
      const ordered = [...withoutDragged];
      ordered.splice(insertionIndex, 0, dragged);
      try {
        await reorderCalendarItems(date, ordered.map((item, displayOrder) => ({
          type: item.type, id: item.id, displayOrder,
        })));
        reloadCalendarData();
      } catch {
        setError('일정 순서를 저장하지 못했습니다. 다시 불러와 주세요.');
        reloadCalendarData();
      }
      return;
    }
    const before = items;
    const reordered = reorderForDateAt(
      itemsForDate(items, date), date, draggedKey, renderedInsertionIndex,
    );
    const orders = new Map(reordered.map((item) => [`${item.type}:${item.id}`, item.displayOrderByDate]));
    invalidateCalendarCache();
    setItems((current) => current.map((item) => {
      const displayOrderByDate = orders.get(`${item.type}:${item.id}`);
      return displayOrderByDate === undefined ? item : { ...item, displayOrderByDate };
    }));
    try {
      await reorderCalendarItems(date, reordered.map((item) => ({
        type: item.type, id: item.id, displayOrder: item.displayOrderByDate[date],
      })));
    } catch {
      setItems(before);
      setError('일정 순서를 저장하지 못했습니다. 이전 순서로 되돌렸습니다.');
    }
  }

  async function toggleImportance(item: CalendarItem, important: boolean) {
    setError('');
    replaceItem({ ...item, important });
    try {
      const updated = item.type === 'IMPORTED_EVENT'
        ? await updateImportedEvent(item.id, { important })
        : await updateTodo(item.id, { important });
      replaceItemPreservingPosition(updated);
    } catch {
      replaceItemPreservingPosition(item);
      setError('중요 상태를 저장하지 못했습니다. 다시 시도해 주세요.');
      throw new Error('importance update failed');
    }
  }

  async function colorCourse(id: string, color: string) {
    invalidateCalendarCache();
    const before = courses;
    const beforeSelected = selectedItem;
    setCourses((current) => current.map((course) => course.id === id ? { ...course, color } : course));
    setItems((current) => current.map((item) => item.courseId === id ? { ...item, color } : item));
    setSelectedItem((current) => current?.courseId === id ? { ...current, color } : current);
    try {
      const updated = await updateCourseColor(id, color);
      setCourses((current) => current.map((course) => course.id === id ? updated : course));
    } catch {
      setCourses(before);
      if (beforeSelected?.courseId === id) setSelectedItem(beforeSelected);
      setError('강좌 색상을 저장하지 못했습니다.');
    }
  }

  async function addPaletteColor(label: string, color: string) {
    const created = await createTodoColor(label, color);
    setPalette((current) => [...current, created].sort((a, b) => a.displayOrder - b.displayOrder));
  }

  async function changePaletteColor(id: string, label: string, color: string) {
    const before = palette;
    setPalette((current) => current.map((entry) => entry.id === id ? { ...entry, label, color } : entry));
    try {
      const updated = await updateTodoColor(id, label, color);
      setPalette((current) => current.map((entry) => entry.id === id ? updated : entry));
    } catch {
      setPalette(before);
      setError('색상을 수정하지 못했습니다.');
      throw new Error('color update failed');
    }
  }

  async function removePaletteColor(id: string) {
    const removed = palette.find((entry) => entry.id === id);
    setPalette((current) => current.filter((entry) => entry.id !== id));
    try {
      await deleteTodoColor(id);
    } catch {
      if (removed) {
        setPalette((current) => {
          if (current.some((entry) => entry.id === removed.id)) return current;
          return [...current, removed]
            .sort((left, right) => left.displayOrder - right.displayOrder)
            .map((entry, displayOrder) => ({ ...entry, displayOrder }));
        });
      }
      setError('색상을 삭제하지 못했습니다.');
    }
  }

  function reloadCalendarData() {
    invalidateCalendarCache();
    setDataRevision((current) => current + 1);
  }

  function selectItem(item: CalendarItem, renderedDate = seoulDateKey(item.startsAt)) {
    setSelectedItem(item);
    setDayPanelOpen(true);
    setCreating(false);
    setLibraryCreating(false);
    setSelectedDate(renderedDate);
  }

  function showMonth() {
    setMonth(dateFromKey(`${weekStart.slice(0, 7)}-01`));
    changeCalendarMode('month');
    clearTransientPanels();
  }

  function showContextMenu(item: CalendarItem, x: number, y: number) {
    setContextMenu({ item, x, y });
  }

  async function archiveItem(item: CalendarItem) {
    setContextMenu(null);
    await moveItem(item, { scheduledDate: null, displayOrder: todoLibrary.length });
  }

  async function confirmContextDelete() {
    if (!deleteCandidate) return;
    const deleting = deleteCandidate;
    if (deleting.type !== 'PERSONAL_TODO') {
      setDeleteCandidate(null);
      setContextMenu(null);
      return;
    }
    const beforeItems = items;
    const beforeLibrary = todoLibrary;
    setItems((current) => current.filter((item) => !sameItem(item, deleting)));
    setTodoLibrary((current) => current.filter((item) => !sameItem(item, deleting)));
    setDeleteCandidate(null);
    setContextMenu(null);
    try {
      await deleteTodo(deleting.id);
      if (selectedItem && sameItem(selectedItem, deleting)) setSelectedItem(null);
      reloadCalendarData();
    } catch {
      setItems(beforeItems);
      setTodoLibrary(beforeLibrary);
      setError('일정을 삭제하지 못했습니다. 다시 시도해 주세요.');
    }
  }

  function clearTransientPanels() {
    setSelectedItem(null);
    setCreating(false);
    setLibraryCreating(false);
    setContextMenu(null);
    setDeleteCandidate(null);
  }

  function closeWeeklyDialog() {
    setCreating(false);
    setSelectedItem(null);
  }

  const layoutClass = `dashboard-layout calendar-sidebar-free ${
    calendarView === 'week' ? 'weekly-focus' : dayPanelOpen ? 'right-panel-open' : 'right-panel-closed'}`;

  const dayPanel = <div className="dashboard-right">
      {compactCalendar && <button type="button" className="day-panel-close" onClick={() => setDayPanelOpen(false)} aria-label="날짜 상세 닫기">닫기 ×</button>}
      <div id="dashboard-selected-day">{creating ? <TodoEditor selectedDate={selectedDate} courses={courses}
        palette={palette} onAddColor={addPaletteColor} onUpdateColor={changePaletteColor}
        onDeleteColor={removePaletteColor} onSave={saveTodo} onClose={() => setCreating(false)} />
        : selectedItem?.type === 'IMPORTED_EVENT' ? <ItemDetail item={selectedItem}
          onToggleImportant={toggleImportance} onChangeCourseColor={colorCourse}
          palette={palette} onAddColor={addPaletteColor} onUpdateColor={changePaletteColor}
          onDeleteColor={removePaletteColor}
          onClose={() => setSelectedItem(null)} />
        : selectedItem?.type === 'PERSONAL_TODO' ? <TodoEditor item={selectedItem} selectedDate={selectedDate}
          courses={courses} palette={palette} onAddColor={addPaletteColor} onUpdateColor={changePaletteColor}
          onDeleteColor={removePaletteColor} onSave={saveTodo} onDelete={removeTodo}
          onClose={() => setSelectedItem(null)} />
        : <TodayPanel date={selectedDate} items={dayItems} error={error} onToggle={(item) => void toggleCompletion(item)}
          onDropItem={(itemKey) => void moveDroppedTodo(itemKey, selectedDate)}
          onReorder={(draggedKey, insertionIndex) => void reorderDay(draggedKey, selectedDate, insertionIndex)}
          onContextMenu={showContextMenu}
          onSelect={selectItem} onCreate={() => { setCreating(true); setSelectedItem(null); }} />}</div>
    </div>;

  return <><div className={layoutClass}>
    <main className="dashboard-main">
      <CalendarWorkspaceHeader mode={calendarView} onModeChange={changeCalendarMode} railControl={railControl}
        context={calendarView === 'week' ? <WeekNavigator label={weekRangeLabel(weekStart, addDaysToDateKey(weekStart, 6))}
          onPrevious={() => changeWeekStart((current) => addDaysToDateKey(current, -7))}
          onCurrent={() => { changeWeekStart(startOfWeekKey(todayKey)); setSelectedDate(todayKey); }}
          onNext={() => changeWeekStart((current) => addDaysToDateKey(current, 7))} /> : undefined}
        actions={<>
          <button className="workspace-utility-button" type="button" aria-expanded={drawer === 'library'}
            onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; }}
            onDrop={(event) => {
              event.preventDefault();
              const itemKey = event.dataTransfer.getData(CALENDAR_DRAG_TYPE);
              if (itemKey) void moveToLibrary(itemKey, todoLibrary.length);
            }}
            onClick={() => setDrawer((current) => current === 'library' ? null : 'library')}>
            미배치 Todo {todoLibrary.length}
          </button>
          <button className="workspace-utility-button" type="button" aria-expanded={drawer === 'recurring'}
            onClick={() => setDrawer((current) => current === 'recurring' ? null : 'recurring')}>
            반복 일정
          </button>
          {calendarView === 'month' && <button className="day-panel-toggle" type="button"
            aria-expanded={dayPanelOpen} aria-controls="dashboard-selected-day"
            onClick={() => setDayPanelOpen(!dayPanelOpen)}>
            {dayPanelOpen ? '날짜 상세 접기' : '날짜 상세 보기'}
          </button>}
        </>} />
      {calendarView === 'month' ? <CalendarBoard month={month} items={items} selectedDate={selectedDate}
        onPrevious={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}
        onNext={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}
        onToday={() => { setMonth(dateFromKey(`${todayKey.slice(0, 7)}-01`)); setSelectedDate(todayKey); }}
        onExpandWeek={() => {
          changeWeekStart(startOfWeekKey(selectedDate));
          changeCalendarMode('week');
          clearTransientPanels();
        }}
        onContextMenu={showContextMenu}
        onDropItem={(itemKey, date) => void moveDroppedTodo(itemKey, date)}
        onSelectDate={(date) => { setDayPanelOpen(true); setSelectedDate(date); setSelectedItem(null); setCreating(false); }}
        onSelectItem={selectItem} /> : <WeekBoard weekStart={weekStart} items={items} selectedDate={selectedDate}
        onToggle={(item) => void toggleCompletion(item)}
        onCreate={(date) => { setSelectedDate(date); setSelectedItem(null); setCreating(true); }}
        onDropItem={(itemKey, date) => void moveDroppedTodo(itemKey, date)}
        onContextMenu={showContextMenu}
        onReorder={(draggedKey, date, insertionIndex) => void reorderDay(draggedKey, date, insertionIndex)}
        onSelectDate={(date) => { setDayPanelOpen(true); setSelectedDate(date); setSelectedItem(null); setCreating(false); }}
        onSelectItem={selectItem} />}
    </main>
    {calendarView === 'month' && dayPanelOpen && !compactCalendar && dayPanel}

  </div>
  {drawer && <div className="calendar-drawer-backdrop" role="presentation" onMouseDown={(event) => {
    if (event.target === event.currentTarget) setDrawer(null);
  }}>
    <aside className="calendar-utility-drawer" role="dialog"
      aria-label={drawer === 'library' ? '미배치 Todo' : '반복 일정'}>
      <button className="calendar-drawer-close" type="button" aria-label="패널 닫기"
        onClick={() => setDrawer(null)}>닫기 ×</button>
      {drawer === 'library' ? <TodoLibrary items={todoLibrary} onCreateTodo={beginLibraryTodo}
        onSelectItem={(item) => { selectItem(item); setDrawer(null); }}
        onMove={moveToLibrary} onReorderItems={reorderLibrary} onContextMenu={showContextMenu} />
        : <RecurringSchedules schedules={recurringSchedules} onCreate={addRecurring}
          onUpdate={changeRecurring} onDelete={removeRecurring}
          palette={palette} onAddColor={addPaletteColor} onUpdateColor={changePaletteColor}
          onDeleteColor={removePaletteColor} />}
    </aside>
  </div>}
  {calendarView === 'month' && dayPanelOpen && compactCalendar && <WeeklyItemDialog
    label="날짜 상세" className="date-detail-dialog" onClose={() => setDayPanelOpen(false)}>
    {dayPanel}
  </WeeklyItemDialog>}
  {calendarView === 'week' && (creating || selectedItem) && <WeeklyItemDialog
    label={creating ? '주간 새 할 일' : '주간 일정 편집'} returnFocusLabel={weeklyAddLabel(selectedDate)}
    onClose={closeWeeklyDialog}>
    {creating ? <TodoEditor selectedDate={selectedDate} courses={courses} palette={palette}
      onAddColor={addPaletteColor} onUpdateColor={changePaletteColor} onDeleteColor={removePaletteColor}
      onSave={saveTodo} onClose={closeWeeklyDialog} />
      : selectedItem?.type === 'IMPORTED_EVENT' ? <ItemDetail item={selectedItem}
        onToggleImportant={toggleImportance} onChangeCourseColor={colorCourse}
        palette={palette} onAddColor={addPaletteColor} onUpdateColor={changePaletteColor}
        onDeleteColor={removePaletteColor} onClose={closeWeeklyDialog} />
      : selectedItem?.type === 'PERSONAL_TODO' ? <TodoEditor item={selectedItem} selectedDate={selectedDate}
        courses={courses} palette={palette} onAddColor={addPaletteColor} onUpdateColor={changePaletteColor}
        onDeleteColor={removePaletteColor} onSave={saveTodo} onDelete={removeTodo}
        onClose={closeWeeklyDialog} /> : null}
  </WeeklyItemDialog>}
  {libraryCreating && <WeeklyItemDialog label="보관함 새 할 일" onClose={() => setLibraryCreating(false)}>
    <TodoEditor selectedDate={todayKey} courses={courses} palette={palette}
      onAddColor={addPaletteColor} onUpdateColor={changePaletteColor} onDeleteColor={removePaletteColor}
      onSave={saveTodo}
      onClose={() => setLibraryCreating(false)} />
  </WeeklyItemDialog>}
  {contextMenu && <ItemContextMenu {...contextMenu} onClose={() => setContextMenu(null)}
    onArchive={(item) => void archiveItem(item)}
    onRequestDelete={(item) => { setContextMenu(null); setDeleteCandidate(item); }} />}
  <ConfirmDialog open={deleteCandidate !== null} title="할 일 삭제 확인"
    message={deleteCandidate ? `${deleteCandidate.title} 항목은 삭제하면 복구할 수 없습니다.` : ''}
    onCancel={() => setDeleteCandidate(null)} onConfirm={() => void confirmContextDelete()} />
  </>;
}

function dateFromKey(date: string) {
  const [year, month, day] = date.split('-').map(Number);
  return new Date(year, month - 1, day);
}


function weeklyAddLabel(date: string) {
  const [year, month, day] = date.split('-').map(Number);
  return `${year}년 ${month}월 ${day}일 새 할 일`;
}

function findItem(items: CalendarItem[], itemKey: string) {
  const [type, id] = itemKey.split(':');
  return items.find((item) => item.type === type && item.id === id);
}

function upsert(items: CalendarItem[], updated: CalendarItem) {
  const index = items.findIndex((item) => item.id === updated.id && item.type === updated.type);
  if (index < 0) return [...items, updated];
  return items.map((item, candidate) => candidate === index ? updated : item);
}

function upsertExisting(items: CalendarItem[], updated: CalendarItem) {
  return items.some((item) => item.id === updated.id && item.type === updated.type) ? upsert(items, updated) : items;
}

function sameItem(left: CalendarItem, right: CalendarItem) {
  return left.type === right.type && left.id === right.id;
}

function preserveCalendarPosition(previous: CalendarItem, updated: CalendarItem): CalendarItem {
  return {
    ...updated,
    startsAt: previous.startsAt,
    originalStartsAt: previous.originalStartsAt,
    displayOrder: previous.displayOrder,
    displayOrderByDate: previous.displayOrderByDate,
    scheduledDate: previous.scheduledDate,
    inLibrary: previous.inLibrary,
    userModified: previous.userModified,
  };
}

function moveInstantToDate(value: string, date: string, allDay: boolean) {
  if (allDay) return new Date(`${date}T00:00:00+09:00`).toISOString();
  const time = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  }).format(new Date(value));
  return new Date(`${date}T${time}+09:00`).toISOString();
}

interface CalendarRange {
  from: string;
  to: string;
}

function calendarRange(view: 'month' | 'week', month: Date, weekStart: string): CalendarRange {
  if (view === 'week') return { from: weekStart, to: addDaysToDateKey(weekStart, 7) };
  return {
    from: localDateKey(new Date(month.getFullYear(), month.getMonth(), 1)),
    to: localDateKey(new Date(month.getFullYear(), month.getMonth() + 1, 1)),
  };
}

function adjacentCalendarRanges(view: 'month' | 'week', month: Date, weekStart: string): CalendarRange[] {
  if (view === 'week') {
    return [-7, 7].map((offset) => {
      const from = addDaysToDateKey(weekStart, offset);
      return { from, to: addDaysToDateKey(from, 7) };
    });
  }
  return [-1, 1].map((offset) => {
    const adjacent = new Date(month.getFullYear(), month.getMonth() + offset, 1);
    return calendarRange('month', adjacent, weekStart);
  });
}

function rangeKey(revision: number, range: CalendarRange) {
  return `${revision}:${range.from}:${range.to}`;
}
