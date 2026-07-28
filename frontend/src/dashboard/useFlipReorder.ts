import { useEffect, useLayoutEffect, useRef } from 'react';

const REORDER_DURATION_MS = 170;

export function useFlipReorder<T extends HTMLElement>(orderKey: string) {
  const containerRef = useRef<T>(null);
  const previousPositions = useRef(new Map<string, DOMRect>());
  const activeAnimations = useRef(new Map<string, Animation>());

  useLayoutEffect(() => {
    const elements = containerRef.current
      ? [...containerRef.current.querySelectorAll<HTMLElement>('[data-flip-key]')]
      : [];
    const reduceMotion = typeof window.matchMedia === 'function'
      && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const nextPositions = new Map<string, DOMRect>();

    elements.forEach((element) => {
      const key = element.dataset.flipKey;
      if (!key) return;
      const activeAnimation = activeAnimations.current.get(key);
      const currentVisualPosition = activeAnimation
        ? element.getBoundingClientRect()
        : previousPositions.current.get(key);
      activeAnimation?.cancel();
      activeAnimations.current.delete(key);
      const finalPosition = element.getBoundingClientRect();
      nextPositions.set(key, finalPosition);
      if (reduceMotion || !currentVisualPosition || typeof element.animate !== 'function') return;
      const x = currentVisualPosition.left - finalPosition.left;
      const y = currentVisualPosition.top - finalPosition.top;
      if (x === 0 && y === 0) return;
      const animation = element.animate([
        { transform: `translate(${x}px, ${y}px)` },
        { transform: 'translate(0, 0)' },
      ], {
        duration: REORDER_DURATION_MS,
        easing: 'cubic-bezier(.2,.8,.2,1)',
      });
      if (animation) activeAnimations.current.set(key, animation);
    });
    previousPositions.current = nextPositions;
  }, [orderKey]);

  useEffect(() => () => {
    activeAnimations.current.forEach((animation) => animation?.cancel());
    activeAnimations.current.clear();
  }, []);

  return containerRef;
}
