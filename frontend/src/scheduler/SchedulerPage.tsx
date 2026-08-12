import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  getCalendarItems,
  scheduleCalendarItem,
  type CalendarItem,
  type ScheduleInput,
} from '../api/calendar';
import { addDaysToDateKey, seoulDateKey, seoulMidnight, startOfWeekKey } from '../dashboard/CalendarBoard';
import { WeeklyScheduler } from './WeeklyScheduler';
import type { CalendarMode } from '../dashboard/CalendarModeTabs';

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

  function changeWeekStart(next: string) {
    if (controlledWeekStart === undefined) setInternalWeekStart(next);
    onWeekStartChange?.(next);
  }

  return <main className="scheduler-page">
    <WeeklyScheduler
      weekDates={weekDates}
      items={items}
      loading={loading}
      error={error}
      mode={mode}
      onModeChange={onModeChange}
      railControl={railControl}
      onPreviousWeek={() => changeWeekStart(addDaysToDateKey(weekStart, -7))}
      onCurrentWeek={() => changeWeekStart(startOfWeekKey(seoulDateKey(new Date().toISOString())))}
      onNextWeek={() => changeWeekStart(addDaysToDateKey(weekStart, 7))}
      onUpdatePlan={(item, plan) => void updatePlan(item, plan)} />
  </main>;
}

function sameItem(a: CalendarItem, b: CalendarItem) {
  return a.type === b.type && a.id === b.id;
}
