import type { DragEvent } from 'react';

export function useCardAsDragPreview(event: DragEvent<HTMLElement>) {
  const card = event.currentTarget;
  const bounds = card.getBoundingClientRect();
  const fallbackX = Math.min(20, Math.max(bounds.width / 2, 0));
  const fallbackY = Math.min(20, Math.max(bounds.height / 2, 0));
  const offsetX = bounds.width > 0
    ? clamp(event.clientX - bounds.left, 0, bounds.width)
    : fallbackX;
  const offsetY = bounds.height > 0
    ? clamp(event.clientY - bounds.top, 0, bounds.height)
    : fallbackY;
  event.dataTransfer.setDragImage?.(card, offsetX, offsetY);
}

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), max);
}
