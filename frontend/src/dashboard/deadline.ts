import { seoulDateKey } from './CalendarBoard';

export function deadlineLabel(deadlineAt: string | null, today: string, allDay = false) {
  if (!deadlineAt) return null;
  const deadline = seoulDateKey(deadlineAt);
  const days = ordinal(deadline) - ordinal(today) - (allDay ? 1 : 0);
  if (days > 0) return `마감까지 ${days}일`;
  if (days === 0) return '오늘 마감';
  return `${Math.abs(days)}일 지남`;
}

function ordinal(date: string) {
  const [year, month, day] = date.split('-').map(Number);
  return Math.floor(Date.UTC(year, month - 1, day) / 86_400_000);
}
