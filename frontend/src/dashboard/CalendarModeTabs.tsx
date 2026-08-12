export type CalendarMode = 'month' | 'week' | 'placement';

interface CalendarModeTabsProps {
  value: CalendarMode;
  onChange(mode: CalendarMode): void;
}

const MODES: Array<{ value: CalendarMode; label: string }> = [
  { value: 'month', label: '월간 달력' },
  { value: 'week', label: '주간 달력' },
  { value: 'placement', label: '시간 배치' },
];

export function CalendarModeTabs({ value, onChange }: CalendarModeTabsProps) {
  return <div className="calendar-mode-tabs" role="group" aria-label="Todo 보기 방식">
    {MODES.map((mode) => <button key={mode.value} type="button"
      className={value === mode.value ? 'active' : ''}
      aria-pressed={value === mode.value}
      onClick={() => onChange(mode.value)}>{mode.label}</button>)}
  </div>;
}
