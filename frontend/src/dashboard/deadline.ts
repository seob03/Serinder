import { seoulDateKey } from './calendarDates';

export function deadlineLabel(deadlineAt: string | null, today: string, allDay = false) {
  if (!deadlineAt) return null;
  const deadline = seoulDateKey(deadlineAt);
  const days = ordinal(deadline) - ordinal(today) - (allDay ? 1 : 0);
  if (days > 0) return `D-${days}`;
  if (days === 0) return 'D-DAY';
  return `D+${Math.abs(days)}`;
}

function ordinal(date: string) {
  const [year, month, day] = date.split('-').map(Number);
  return Math.floor(Date.UTC(year, month - 1, day) / 86_400_000);
}
