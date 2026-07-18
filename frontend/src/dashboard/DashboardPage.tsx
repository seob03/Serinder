import { useEffect, useMemo, useState } from 'react';
import {
  createTodo, deleteTodo, getCalendarItems, getCourses, updateCourseColor,
  updateImportedEvent, updateTodo, type CalendarItem, type Course, type TodoInput,
} from '../api/calendar';
import { TodoEditor } from '../todos/TodoEditor';
import { CalendarBoard, itemsForDate, localDateKey, seoulDateKey } from './CalendarBoard';
import { ItemDetail } from './ItemDetail';
import { Sidebar } from './Sidebar';
import { TodayPanel } from './TodayPanel';
import { WeekBoard } from './WeekBoard';

interface DashboardPageProps {
  revision?: number;
  onOpenImport?(): void;
}

export function DashboardPage({ revision = 0, onOpenImport }: DashboardPageProps) {
  const today = useMemo(() => new Date(), []);
  const [month, setMonth] = useState(() => new Date(today.getFullYear(), today.getMonth(), 1));
  const [calendarView, setCalendarView] = useState<'month' | 'week'>('month');
  const [weekStart, setWeekStart] = useState(() => startOfWeek(today));
  const [selectedDate, setSelectedDate] = useState(() => localDateKey(today));
  const [courses, setCourses] = useState<Course[]>([]);
  const [items, setItems] = useState<CalendarItem[]>([]);
  const [visibleCourseIds, setVisibleCourseIds] = useState<Set<string>>(new Set());
  const [view, setView] = useState<'all' | 'completed'>('all');
  const [selectedItem, setSelectedItem] = useState<CalendarItem | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    getCourses().then((loaded) => {
      if (!active) return;
      setCourses((currentCourses) => {
        const knownIds = new Set(currentCourses.map((course) => course.id));
        setVisibleCourseIds((currentVisible) => {
          const next = new Set(currentVisible);
          loaded.filter((course) => !knownIds.has(course.id)).forEach((course) => next.add(course.id));
          return next;
        });
        return loaded;
      });
    }).catch(() => { if (active) setError('강좌 정보를 불러오지 못했습니다.'); });
    return () => { active = false; };
  }, [revision]);

  useEffect(() => {
    let active = true;
    const from = calendarView === 'month'
      ? new Date(month.getFullYear(), month.getMonth(), 1)
      : weekStart;
    const to = calendarView === 'month'
      ? new Date(month.getFullYear(), month.getMonth() + 1, 1)
      : addDays(weekStart, 7);
    setLoading(true);
    getCalendarItems(from, to).then((loaded) => { if (active) setItems(loaded); })
      .catch(() => { if (active) setError('일정을 불러오지 못했습니다.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [calendarView, month, revision, weekStart]);

  const visibleItems = items.filter((item) =>
    (item.type === 'PERSONAL_TODO' || (item.courseId && visibleCourseIds.has(item.courseId)))
    && (view === 'all' || item.completed));
  const dayItems = itemsForDate(visibleItems, selectedDate);

  function replaceItem(updated: CalendarItem) {
    setItems((current) => current.map((item) => item.id === updated.id && item.type === updated.type ? updated : item));
    setSelectedItem((current) => current?.id === updated.id ? updated : current);
  }

  async function toggleCompletion(item: CalendarItem) {
    const completed = !item.completed;
    setError('');
    replaceItem({ ...item, completed });
    try {
      const updated = item.type === 'IMPORTED_EVENT'
        ? await updateImportedEvent(item.id, { completed })
        : await updateTodo(item.id, { completed });
      replaceItem(updated);
    } catch {
      replaceItem(item);
      setError('완료 상태를 저장하지 못했습니다. 다시 시도해 주세요.');
    }
  }

  async function saveNote(item: CalendarItem, note: string) {
    const updated = await updateImportedEvent(item.id, { note: note || null });
    replaceItem(updated);
  }

  async function saveTodo(input: TodoInput) {
    if (selectedItem?.type === 'PERSONAL_TODO') {
      replaceItem(await updateTodo(selectedItem.id, input));
    } else {
      const created = await createTodo(input);
      setItems((current) => [...current, created]);
      setSelectedItem(created);
    }
    setCreating(false);
  }

  async function removeTodo() {
    if (!selectedItem || selectedItem.type !== 'PERSONAL_TODO') return;
    await deleteTodo(selectedItem.id);
    setItems((current) => current.filter((item) => item.id !== selectedItem.id));
    setSelectedItem(null);
  }

  async function colorCourse(id: string, color: string) {
    const before = courses;
    setCourses((current) => current.map((course) => course.id === id ? { ...course, color } : course));
    setItems((current) => current.map((item) => item.courseId === id ? { ...item, color } : item));
    try {
      const updated = await updateCourseColor(id, color);
      setCourses((current) => current.map((course) => course.id === id ? updated : course));
    } catch {
      setCourses(before);
      setError('강좌 색상을 저장하지 못했습니다.');
    }
  }

  function selectItem(item: CalendarItem) {
    setSelectedItem(item);
    setCreating(false);
    setSelectedDate(seoulDateKey(item.startsAt));
  }

  return <div className="dashboard-layout">
    <Sidebar courses={courses} visibleCourseIds={visibleCourseIds} view={view} onView={setView}
      onToggleCourse={(id) => setVisibleCourseIds((current) => {
        const next = new Set(current); next.has(id) ? next.delete(id) : next.add(id); return next;
      })} onColor={(id, color) => void colorCourse(id, color)} />
    <main className="dashboard-main">
      <div className="dashboard-actions"><button type="button" onClick={onOpenImport}>ICS 가져오기</button></div>
      {loading && <p role="status">일정을 불러오는 중…</p>}
      {calendarView === 'month' ? <CalendarBoard month={month} items={visibleItems} selectedDate={selectedDate}
        onPrevious={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}
        onNext={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}
        onToday={() => { setMonth(new Date(today.getFullYear(), today.getMonth(), 1)); setSelectedDate(localDateKey(today)); }}
        onExpandWeek={() => { setWeekStart(startOfWeek(dateFromKey(selectedDate))); setCalendarView('week'); }}
        onSelectDate={(date) => { setSelectedDate(date); setSelectedItem(null); setCreating(false); }}
        onSelectItem={selectItem} /> : <WeekBoard weekStart={weekStart} items={visibleItems} selectedDate={selectedDate}
        onPrevious={() => setWeekStart((current) => addDays(current, -7))}
        onNext={() => setWeekStart((current) => addDays(current, 7))}
        onThisWeek={() => { setWeekStart(startOfWeek(today)); setSelectedDate(localDateKey(today)); }}
        onShowMonth={() => { setMonth(new Date(weekStart.getFullYear(), weekStart.getMonth(), 1)); setCalendarView('month'); }}
        onSelectDate={(date) => { setSelectedDate(date); setSelectedItem(null); setCreating(false); }}
        onSelectItem={selectItem} />}
    </main>
    <div className="dashboard-right">
      {creating ? <TodoEditor selectedDate={selectedDate} onSave={saveTodo} onClose={() => setCreating(false)} />
        : selectedItem?.type === 'IMPORTED_EVENT' ? <ItemDetail item={selectedItem} onSaveNote={saveNote} onClose={() => setSelectedItem(null)} />
        : selectedItem?.type === 'PERSONAL_TODO' ? <TodoEditor item={selectedItem} selectedDate={selectedDate}
          onSave={saveTodo} onDelete={removeTodo} onClose={() => setSelectedItem(null)} />
        : <TodayPanel date={selectedDate} items={dayItems} error={error} onToggle={(item) => void toggleCompletion(item)}
          onSelect={selectItem} onCreate={() => { setCreating(true); setSelectedItem(null); }} />}
    </div>
  </div>;
}

function dateFromKey(date: string) {
  const [year, month, day] = date.split('-').map(Number);
  return new Date(year, month - 1, day);
}

function addDays(date: Date, days: number) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
}

function startOfWeek(date: Date) {
  return addDays(date, -date.getDay());
}
