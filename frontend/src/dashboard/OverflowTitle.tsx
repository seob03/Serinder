import { useLayoutEffect, useRef, useState } from 'react';

interface OverflowTitleProps {
  text: string;
  className?: string;
}

export function OverflowTitle({ text, className }: OverflowTitleProps) {
  const viewportRef = useRef<HTMLSpanElement>(null);
  const measureRef = useRef<HTMLSpanElement>(null);
  const [overflowDistance, setOverflowDistance] = useState(0);

  useLayoutEffect(() => {
    const viewport = viewportRef.current;
    const measure = measureRef.current;
    if (!viewport || !measure) return;
    const update = () => setOverflowDistance(Math.max(0, measure.scrollWidth - viewport.clientWidth));
    update();
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(update);
    observer?.observe(viewport);
    observer?.observe(measure);
    window.addEventListener('resize', update);
    return () => {
      observer?.disconnect();
      window.removeEventListener('resize', update);
    };
  }, [text]);

  const overflowing = overflowDistance > 1;
  const duration = Math.min(8, Math.max(2.5, overflowDistance / 55));
  return <span ref={viewportRef} className={`overflow-title${className ? ` ${className}` : ''}`}
    data-overflow={overflowing} title={text}
    style={{
      '--marquee-distance': `${overflowDistance}px`,
      '--marquee-duration': `${duration}s`,
    } as React.CSSProperties}>
    <span ref={measureRef}
      className={`overflow-title-measure${overflowing ? ' overflow-title-track' : ''}`}>{text}</span>
  </span>;
}
