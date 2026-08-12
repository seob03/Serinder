interface WeekNavigatorProps {
  label: string;
  onPrevious(): void;
  onCurrent(): void;
  onNext(): void;
  className?: string;
}

export function WeekNavigator({ label, onPrevious, onCurrent, onNext, className = '' }: WeekNavigatorProps) {
  return <div className={`week-navigator ${className}`.trim()} aria-label="주차 이동">
    <button type="button" aria-label="이전 주" onClick={onPrevious}>‹</button>
    <button className="week-navigator-current" type="button" aria-label="이번 주" onClick={onCurrent}>
      <span>{label}</span><small>이번 주</small>
    </button>
    <button type="button" aria-label="다음 주" onClick={onNext}>›</button>
  </div>;
}
