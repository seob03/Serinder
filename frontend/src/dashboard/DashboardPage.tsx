import { useEffect, useMemo, useRef, useState } from 'react';
import {
  createLibraryTodo, createRecurringSchedule, createTodo, createTodoColor, createTodoFolder,
  deleteRecurringSchedule, deleteTodo, deleteTodoColor,
  deleteTodoFolder, getCalendarItems, getCourses, getRecurringSchedules, getTodoFolders,
  getTodoColors, getTodoLibrary, getCalendarSubscription, reorderCalendarItems, refreshCalendarSubscription,
  reorderTodoColors, reorderTodoFolders,
  saveCalendarSubscription, deleteCalendarSubscription, moveCalendarItem, updateCourseColor, updateImportedEvent,
  updateRecurringSchedule, updateTodo, updateTodoFolder,
  type CalendarItem, type CalendarSubscription, type Course, type RecurringSchedule,
  type RecurringScheduleInput, type TodoColor, type TodoFolder, type TodoInput,
} from '../api/calendar';
import { TodoEditor } from '../todos/TodoEditor';
import { CalendarIntegrationDialog } from '../import/CalendarIntegrationDialog';
import { EcampusSyncDialog } from '../import/EcampusSyncDialog';
import { reorderForDateAt, sortItemsForDate } from '../todos/todoScheduling';
import {
  addDaysToDateKey, CalendarBoard, itemsForDate, localDateKey, seoulDateKey,
  seoulMidnight, startOfWeekKey,
} from './CalendarBoard';
import { ItemDetail } from './ItemDetail';
import { Sidebar } from './Sidebar';
import { TodayPanel } from './TodayPanel';
import { WeekBoard } from './WeekBoard';
import { WeeklyItemDialog } from './WeeklyItemDialog';
import { ItemContextMenu } from './ItemContextMenu';
import { ChevronIcon } from './Icons';
import { ConfirmDialog } from './ConfirmDialog';
import { SerinderAiPanel } from '../ai/SerinderAiPanel';

interface DashboardPageProps {
  userEmail?: string;
  onLogout?(): Promise<void> | void;
}

export function DashboardPage({ userEmail, onLogout }: DashboardPageProps = {}) {
  const today = useMemo(() => new Date(), []);
  const todayKey = useMemo(() => seoulDateKey(today.toISOString()), [today]);
  const [month, setMonth] = useState(() => dateFromKey(`${todayKey.slice(0, 7)}-01`));
  const [calendarView, setCalendarView] = useState<'month' | 'week'>('month');
  const [weekStart, setWeekStart] = useState(() => startOfWeekKey(todayKey));
  const [selectedDate, setSelectedDate] = useState(todayKey);
  const [courses, setCourses] = useState<Course[]>([]);
  const [palette, setPalette] = useState<TodoColor[]>([]);
  const [folders, setFolders] = useState<TodoFolder[]>([]);
  const [items, setItems] = useState<CalendarItem[]>([]);
  const [todoLibrary, setTodoLibrary] = useState<CalendarItem[]>([]);
  const [recurringSchedules, setRecurringSchedules] = useState<RecurringSchedule[]>([]);
  const [subscription, setSubscription] = useState<CalendarSubscription>({ configured: false });
  const [dataRevision, setDataRevision] = useState(0);
  const [integrationOpen, setIntegrationOpen] = useState(false);
  const [ecampusSyncMode, setEcampusSyncMode] = useState<'schedules' | 'documents' | null>(null);
  const [aiOpen, setAiOpen] = useState(false);
  const [view, setView] = useState<'all' | 'remaining'>('all');
  const [leftPanelOpen, setLeftPanelOpen] = useState(true);
  const [weekLeftPanelOpen, setWeekLeftPanelOpen] = useState(false);
  const [selectedItem, setSelectedItem] = useState<CalendarItem | null>(null);
  const [creating, setCreating] = useState(false);
  const [libraryCreating, setLibraryCreating] = useState(false);
  const [contextMenu, setContextMenu] = useState<{ item: CalendarItem; x: number; y: number } | null>(null);
  const [deleteCandidate, setDeleteCandidate] = useState<CalendarItem | null>(null);
  const [error, setError] = useState('');
  const weeklyDialogWasOpen = useRef(false);
  const placementSequence = useRef(new Map<string, number>());
  const paletteReorderSequence = useRef(0);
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
    getCalendarSubscription().then((loaded) => { if (active) setSubscription(loaded); })
      .catch(() => { if (active) setError('ICS 구독 정보를 불러오지 못했습니다.'); });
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
    getTodoFolders().then((loaded) => { if (active) setFolders(loaded); })
      .catch(() => { if (active) setError('Todo 폴더를 불러오지 못했습니다.'); });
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

  const visibleItems = items.filter((item) => view === 'all' || !item.completed);
  const dayItems = itemsForDate(visibleItems, selectedDate);
  const leftPanelVisible = calendarView === 'month' ? leftPanelOpen : weekLeftPanelOpen;

  function invalidateCalendarCache() {
    calendarCacheGeneration.current += 1;
    calendarCache.current.clear();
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

  async function saveNote(item: CalendarItem, note: string) {
    const updated = await updateImportedEvent(item.id, { note: note || null });
    replaceItemPreservingPosition(updated);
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

  async function addFolder(name: string) {
    try {
      const created = await createTodoFolder(name);
      setFolders((current) => [...current, created]);
    } catch { setError('Todo 폴더를 만들지 못했습니다.'); }
  }

  function beginLibraryTodo() {
    setSelectedItem(null);
    setCreating(false);
    setLibraryCreating(true);
  }

  async function reorderFolders(folderIds: string[]) {
    const before = folders;
    const byId = new Map(folders.map((folder) => [folder.id, folder]));
    setFolders(folderIds.map((id, index) => ({ ...byId.get(id)!, displayOrder: index })));
    try {
      setFolders(await reorderTodoFolders(folderIds));
    } catch {
      setFolders(before);
      setError('Todo 폴더 순서를 저장하지 못했습니다.');
    }
  }

  async function changeFolder(id: string, patch: { name?: string; collapsed?: boolean }) {
    const before = folders;
    setFolders((current) => current.map((folder) => folder.id === id ? { ...folder, ...patch } : folder));
    try {
      const updated = await updateTodoFolder(id, patch);
      setFolders((current) => current.map((folder) => folder.id === id ? updated : folder));
      if (patch.name) {
        invalidateCalendarCache();
        setItems((current) => current.map((item) => item.folderId === id ? { ...item, folderName: updated.name } : item));
        setTodoLibrary((current) => current.map((item) => item.folderId === id ? { ...item, folderName: updated.name } : item));
      }
    } catch {
      setFolders(before);
      setError('Todo 폴더 변경을 저장하지 못했습니다.');
    }
  }

  async function removeFolder(id: string) {
    invalidateCalendarCache();
    const beforeFolders = folders;
    const beforeItems = items;
    const beforeLibrary = todoLibrary;
    const beforeSelectedItem = selectedItem;
    setFolders((current) => current.filter((folder) => folder.id !== id));
    setItems((current) => removeFolderContents(current, id));
    setTodoLibrary((current) => removeFolderContents(current, id));
    setSelectedItem((current) => current?.folderId !== id
      ? current
      : current.type === 'IMPORTED_EVENT' ? { ...current, folderId: null, folderName: null } : null);
    try { await deleteTodoFolder(id); }
    catch {
      setFolders(beforeFolders); setItems(beforeItems); setTodoLibrary(beforeLibrary);
      setSelectedItem(beforeSelectedItem);
      setError('Todo 폴더를 삭제하지 못했습니다.');
    }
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
    await moveItem(item, { scheduledDate: date, folderId: null, displayOrder: itemsForDate(items, date).length });
  }

  async function moveToLibrary(itemKey: string, folderId: string | null, displayOrder: number) {
    const item = findItem([...items, ...todoLibrary], itemKey);
    if (!item) return;
    await moveItem(item, { scheduledDate: null, folderId, displayOrder });
  }

  async function moveItem(
    item: CalendarItem,
    placement: { scheduledDate: string | null; folderId: string | null; displayOrder: number },
  ) {
    const key = `${item.type}:${item.id}`;
    const sequence = (placementSequence.current.get(key) ?? 0) + 1;
    placementSequence.current.set(key, sequence);
    const beforeItems = items;
    const beforeLibrary = todoLibrary;
    const optimistic = placement.scheduledDate === null
      ? { ...item, scheduledDate: null, inLibrary: true, userModified: true,
        folderId: placement.folderId,
        folderName: folders.find((folder) => folder.id === placement.folderId)?.name ?? null,
        displayOrder: placement.displayOrder }
      : { ...item, scheduledDate: placement.scheduledDate, inLibrary: false, userModified: true,
        folderId: null, folderName: null, displayOrder: placement.displayOrder,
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
      await moveItem(dragged, { scheduledDate: date, folderId: null, displayOrder: insertionIndex });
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

  async function addPaletteColor(color: string) {
    paletteReorderSequence.current += 1;
    const created = await createTodoColor(color);
    setPalette((current) => [...current, created].sort((a, b) => a.displayOrder - b.displayOrder));
  }

  async function removePaletteColor(id: string) {
    paletteReorderSequence.current += 1;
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

  async function reorderPalette(ids: string[]) {
    const sequence = ++paletteReorderSequence.current;
    const before = palette;
    const byId = new Map(palette.map((entry) => [entry.id, entry]));
    setPalette(ids.map((id, displayOrder) => ({ ...byId.get(id)!, displayOrder })));
    try {
      const reordered = await reorderTodoColors(ids);
      if (paletteReorderSequence.current === sequence) setPalette(reordered);
    }
    catch {
      if (paletteReorderSequence.current === sequence) {
        setPalette(before);
        setError('색상 순서를 저장하지 못했습니다.');
      }
    }
  }

  async function saveSubscription(url: string) {
    const saved = await saveCalendarSubscription(url);
    setSubscription(saved);
    reloadCalendarData();
  }

  async function refreshSubscription() {
    const refreshed = await refreshCalendarSubscription();
    setSubscription(refreshed);
    reloadCalendarData();
  }

  async function removeSubscription() {
    await deleteCalendarSubscription();
    setSubscription({ configured: false });
    reloadCalendarData();
  }

  function reloadCalendarData() {
    invalidateCalendarCache();
    setDataRevision((current) => current + 1);
  }

  function selectItem(item: CalendarItem, renderedDate = seoulDateKey(item.startsAt)) {
    setSelectedItem(item);
    setCreating(false);
    setLibraryCreating(false);
    setSelectedDate(renderedDate);
  }

  function showMonth() {
    setMonth(dateFromKey(`${weekStart.slice(0, 7)}-01`));
    setCalendarView('month');
    setAiOpen(false);
    clearTransientPanels();
  }

  function showContextMenu(item: CalendarItem, x: number, y: number) {
    setContextMenu({ item, x, y });
  }

  async function archiveItem(item: CalendarItem) {
    setContextMenu(null);
    const rootOrder = todoLibrary.filter((candidate) => candidate.folderId === null).length;
    await moveItem(item, { scheduledDate: null, folderId: null, displayOrder: rootOrder });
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

  function setLeftPanelVisible(open: boolean) {
    (calendarView === 'month' ? setLeftPanelOpen : setWeekLeftPanelOpen)(open);
  }

  const layoutClass = `dashboard-layout ${leftPanelVisible ? 'left-panel-open' : 'left-panel-closed'} ${
    calendarView === 'week' ? 'weekly-focus' : 'right-panel-open'}`;

  return <><div className={layoutClass}>
    <div className="dashboard-left">
      <PanelToggle side="left" expanded={leftPanelVisible} controls="dashboard-sidebar"
        onToggle={() => setLeftPanelVisible(!leftPanelVisible)} />
      <div id="dashboard-sidebar" className="sidebar-shell" data-open={leftPanelVisible}
        aria-hidden={!leftPanelVisible} inert={!leftPanelVisible}>
        <Sidebar view={view} onView={setView}
        folders={folders} todos={todoLibrary}
        onCreateTodo={beginLibraryTodo} onCreateFolder={addFolder} onUpdateFolder={changeFolder}
        onDeleteFolder={removeFolder} onMoveTodo={moveToLibrary} onReorderFolders={reorderFolders}
        interactionResetKey={calendarView}
        recurringSchedules={recurringSchedules} onCreateRecurring={addRecurring}
        onUpdateRecurring={changeRecurring} onDeleteRecurring={removeRecurring}
        palette={palette} onAddColor={addPaletteColor}
        onDeleteColor={removePaletteColor} onReorderColors={reorderPalette}
        onSelectTodo={selectItem}
        onOpenAi={() => {
          setAiOpen(true);
          setEcampusSyncMode(null);
          setIntegrationOpen(false);
        }}
        onOpenEcampusSchedules={() => {
          setAiOpen(false);
          setEcampusSyncMode('schedules');
          setIntegrationOpen(false);
        }}
        onOpenEcampusDocuments={() => {
          setAiOpen(false);
          setEcampusSyncMode('documents');
          setIntegrationOpen(false);
        }}
        onOpenIntegration={() => {
          setAiOpen(false);
          setEcampusSyncMode(null);
          setIntegrationOpen(true);
        }}
        userEmail={userEmail} onLogout={onLogout} onTodoContextMenu={showContextMenu} /></div>
    </div>
    <main className="dashboard-main">
      {calendarView === 'month' ? <CalendarBoard month={month} items={visibleItems} selectedDate={selectedDate}
        onPrevious={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}
        onNext={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}
        onToday={() => { setMonth(dateFromKey(`${todayKey.slice(0, 7)}-01`)); setSelectedDate(todayKey); }}
        onExpandWeek={() => {
          setWeekStart(startOfWeekKey(selectedDate));
          setCalendarView('week');
          setAiOpen(false);
          clearTransientPanels();
        }}
        onContextMenu={showContextMenu}
        onDropItem={(itemKey, date) => void moveDroppedTodo(itemKey, date)}
        onSelectDate={(date) => { setSelectedDate(date); setSelectedItem(null); setCreating(false); }}
        onSelectItem={selectItem} /> : <WeekBoard weekStart={weekStart} items={visibleItems} selectedDate={selectedDate}
        onPrevious={() => setWeekStart((current) => addDaysToDateKey(current, -7))}
        onNext={() => setWeekStart((current) => addDaysToDateKey(current, 7))}
        onThisWeek={() => {
          setWeekStart(startOfWeekKey(todayKey)); setSelectedDate(todayKey);
        }}
        onShowMonth={showMonth}
        onToggle={(item) => void toggleCompletion(item)}
        onCreate={(date) => { setSelectedDate(date); setSelectedItem(null); setCreating(true); }}
        onDropItem={(itemKey, date) => void moveDroppedTodo(itemKey, date)}
        onContextMenu={showContextMenu}
        onReorder={(draggedKey, date, insertionIndex) => void reorderDay(draggedKey, date, insertionIndex)}
        onSelectDate={(date) => { setSelectedDate(date); setSelectedItem(null); setCreating(false); }}
        onSelectItem={selectItem} />}
    </main>
    {calendarView === 'month' && <div className="dashboard-right">
      <div id="dashboard-selected-day">{creating ? <TodoEditor selectedDate={selectedDate} courses={courses}
        palette={palette} onAddColor={addPaletteColor} onDeleteColor={removePaletteColor}
        onReorderColors={reorderPalette} onSave={saveTodo} onClose={() => setCreating(false)} />
        : selectedItem?.type === 'IMPORTED_EVENT' ? <ItemDetail item={selectedItem} onSaveNote={saveNote}
          onToggleImportant={toggleImportance} onChangeCourseColor={colorCourse}
          palette={palette} onAddColor={addPaletteColor} onDeleteColor={removePaletteColor}
          onReorderColors={reorderPalette}
          onClose={() => setSelectedItem(null)} />
        : selectedItem?.type === 'PERSONAL_TODO' ? <TodoEditor item={selectedItem} selectedDate={selectedDate}
          courses={courses} palette={palette} onAddColor={addPaletteColor} onDeleteColor={removePaletteColor}
          onReorderColors={reorderPalette} onSave={saveTodo} onDelete={removeTodo}
          onClose={() => setSelectedItem(null)} />
        : <TodayPanel date={selectedDate} items={dayItems} error={error} onToggle={(item) => void toggleCompletion(item)}
          onDropItem={(itemKey) => void moveDroppedTodo(itemKey, selectedDate)}
          onReorder={(draggedKey, insertionIndex) => void reorderDay(draggedKey, selectedDate, insertionIndex)}
          onContextMenu={showContextMenu}
          onSelect={selectItem} onCreate={() => { setCreating(true); setSelectedItem(null); }} />}</div>
    </div>}
  </div>
  {calendarView === 'week' && (creating || selectedItem) && <WeeklyItemDialog
    label={creating ? '주간 새 할 일' : '주간 일정 편집'} returnFocusLabel={weeklyAddLabel(selectedDate)}
    onClose={closeWeeklyDialog}>
    {creating ? <TodoEditor selectedDate={selectedDate} courses={courses} palette={palette}
      onAddColor={addPaletteColor} onDeleteColor={removePaletteColor} onReorderColors={reorderPalette}
      onSave={saveTodo} onClose={closeWeeklyDialog} />
      : selectedItem?.type === 'IMPORTED_EVENT' ? <ItemDetail item={selectedItem}
        onSaveNote={async (item, note) => { await saveNote(item, note); closeWeeklyDialog(); }}
        onToggleImportant={toggleImportance} onChangeCourseColor={colorCourse}
        palette={palette} onAddColor={addPaletteColor} onDeleteColor={removePaletteColor}
        onReorderColors={reorderPalette} onClose={closeWeeklyDialog} />
      : selectedItem?.type === 'PERSONAL_TODO' ? <TodoEditor item={selectedItem} selectedDate={selectedDate}
        courses={courses} palette={palette} onAddColor={addPaletteColor} onDeleteColor={removePaletteColor}
        onReorderColors={reorderPalette} onSave={saveTodo} onDelete={removeTodo}
        onClose={closeWeeklyDialog} /> : null}
  </WeeklyItemDialog>}
  {libraryCreating && <WeeklyItemDialog label="Todo 보관함 새 할 일" onClose={() => setLibraryCreating(false)}>
    <TodoEditor selectedDate={todayKey} courses={courses} palette={palette}
      onAddColor={addPaletteColor} onDeleteColor={removePaletteColor} onReorderColors={reorderPalette}
      onSave={saveTodo}
      onClose={() => setLibraryCreating(false)} />
  </WeeklyItemDialog>}
  <CalendarIntegrationDialog open={integrationOpen} subscription={subscription}
    onClose={() => setIntegrationOpen(false)} onImported={reloadCalendarData}
    onSaveSubscription={saveSubscription} onRefreshSubscription={refreshSubscription}
    onDeleteSubscription={removeSubscription} />
  <EcampusSyncDialog open={ecampusSyncMode !== null} mode={ecampusSyncMode ?? 'schedules'}
    onClose={() => setEcampusSyncMode(null)}
    onSynced={(mode) => { if (mode === 'schedules') reloadCalendarData(); }} />
  {aiOpen && <SerinderAiPanel onClose={() => setAiOpen(false)} />}
  {contextMenu && <ItemContextMenu {...contextMenu} onClose={() => setContextMenu(null)}
    onArchive={(item) => void archiveItem(item)}
    onRequestDelete={(item) => { setContextMenu(null); setDeleteCandidate(item); }} />}
  <ConfirmDialog open={deleteCandidate !== null} title="할 일 삭제 확인"
    message={deleteCandidate ? `${deleteCandidate.title} 항목은 삭제하면 복구할 수 없습니다.` : ''}
    onCancel={() => setDeleteCandidate(null)} onConfirm={() => void confirmContextDelete()} />
  </>;
}

interface PanelToggleProps {
  side: 'left';
  expanded: boolean;
  controls: string;
  onToggle(): void;
}

function PanelToggle({ side, expanded, controls, onToggle }: PanelToggleProps) {
  const sideLabel = '왼쪽';
  return <button className={`panel-toggle panel-toggle-${side}${expanded ? '' : ' panel-bookmark'}`} type="button"
    data-expanded={expanded}
    aria-label={`${sideLabel} 패널 ${expanded ? '닫기' : '열기'}`}
    aria-controls={controls} aria-expanded={expanded} onClick={onToggle}>
    <ChevronIcon direction={expanded ? 'left' : 'right'} />
  </button>;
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
    folderId: previous.folderId,
    folderName: previous.folderName,
  };
}

function removeFolderContents(collection: CalendarItem[], folderId: string) {
  return collection.flatMap((item) => {
    if (item.folderId !== folderId) return [item];
    if (item.type === 'PERSONAL_TODO') return [];
    return [{ ...item, folderId: null, folderName: null }];
  });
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
