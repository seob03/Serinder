import { useLayoutEffect, useRef } from 'react';

const REORDER_DURATION_MS = 170;

export function useFlipReorder<T extends HTMLElement>(orderKey: string) {
  const containerRef = useRef<T>(null);
  const previousPositions = useRef(new Map<string, DOMRect>());

  useLayoutEffect(() => {
    const elements = containerRef.current
      ? [...containerRef.current.querySelectorAll<HTMLElement>('[data-flip-key]')]
      : [];
    const nextPositions = new Map<string, DOMRect>();
    elements.forEach((element) => {
      const key = element.dataset.flipKey;
      if (key) nextPositions.set(key, element.getBoundingClientRect());
    });

    const reduceMotion = typeof window.matchMedia === 'function'
      && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!reduceMotion) {
      elements.forEach((element) => {
        const key = element.dataset.flipKey;
        const previous = key ? previousPositions.current.get(key) : undefined;
        const next = key ? nextPositions.get(key) : undefined;
        if (!previous || !next || typeof element.animate !== 'function') return;
        const x = previous.left - next.left;
        const y = previous.top - next.top;
        if (x === 0 && y === 0) return;
        element.animate([
          { transform: `translate(${x}px, ${y}px)` },
          { transform: 'translate(0, 0)' },
        ], {
          duration: REORDER_DURATION_MS,
          easing: 'cubic-bezier(.2,.8,.2,1)',
        });
      });
    }
    previousPositions.current = nextPositions;
  }, [orderKey]);

  return containerRef;
}
