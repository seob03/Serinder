import { useEffect, useRef } from 'react';

interface WeekNavigatorProps {
  label: string;
  onPrevious(): void;
  onCurrent(): void;
  onNext(): void;
  className?: string;
  dragActive?: boolean;
  onDragPrevious?(): void;
  onDragNext?(): void;
  dragDelay?: number;
}

export function WeekNavigator({ label, onPrevious, onCurrent, onNext, className = '',
  dragActive = false, onDragPrevious, onDragNext, dragDelay = 700 }: WeekNavigatorProps) {
  const timer = useRef<number | null>(null);

  function clearDragTimer() {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
  }

  function scheduleDragNavigation(action?: () => void) {
    clearDragTimer();
    if (!dragActive || !action) return;
    timer.current = window.setTimeout(() => {
      action();
      timer.current = null;
    }, dragDelay);
  }

  useEffect(() => clearDragTimer, []);

  const classNames = `week-navigator${dragActive ? ' is-drag-active' : ''} ${className}`.trim();
  return <div className={classNames} aria-label="주차 이동">
    <button type="button" className="week-navigator-edge" aria-label={dragActive ? '이전 주로 이동' : '이전 주'}
      onClick={onPrevious} onDragOver={(event) => { if (dragActive) event.preventDefault(); }}
      onDragEnter={() => scheduleDragNavigation(onDragPrevious)} onDragLeave={clearDragTimer}>
      <span>‹</span><b>이전 주로 이동</b>
    </button>
    <button className="week-navigator-current" type="button" aria-label="이번 주" onClick={onCurrent}>
      <span>{label}</span><small>이번 주</small>
    </button>
    <button type="button" className="week-navigator-edge" aria-label={dragActive ? '다음 주로 이동' : '다음 주'}
      onClick={onNext} onDragOver={(event) => { if (dragActive) event.preventDefault(); }}
      onDragEnter={() => scheduleDragNavigation(onDragNext)} onDragLeave={clearDragTimer}>
      <b>다음 주로 이동</b><span>›</span>
    </button>
  </div>;
}
