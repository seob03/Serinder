import type { DragEvent } from 'react';

interface DragPointerOffset {
  x: number;
  y: number;
}

export function useCardAsDragPreview(
  event: DragEvent<HTMLElement>,
  contextClassName: string,
  pointerOffset?: DragPointerOffset | null,
) {
  document.querySelectorAll('.todo-drag-preview-host').forEach((existing) => existing.remove());
  const card = event.currentTarget;
  const bounds = card.getBoundingClientRect();
  const preview = card.cloneNode(true) as HTMLElement;
  const host = document.createElement('div');
  const width = Math.max(bounds.width, card.offsetWidth);
  const height = Math.max(bounds.height, card.offsetHeight);
  const borderRadius = window.getComputedStyle(card).borderRadius || '0.5rem';

  host.className = `todo-drag-preview-host ${contextClassName}`;
  Object.assign(host.style, {
    position: 'fixed',
    left: `${-Math.max(width + 50, 1000)}px`,
    top: '0',
    width: `${width}px`,
    height: `${height}px`,
    margin: '0',
    padding: '0',
    overflow: 'hidden',
    borderRadius,
    background: 'transparent',
    pointerEvents: 'none',
    zIndex: '2147483647',
  });
  preview.classList.add('todo-drag-preview-card');
  preview.removeAttribute('draggable');
  preview.setAttribute('aria-hidden', 'true');
  Object.assign(preview.style, {
    boxSizing: 'border-box',
    width: `${width}px`,
    minWidth: `${width}px`,
    maxWidth: `${width}px`,
    height: `${height}px`,
    minHeight: `${height}px`,
    maxHeight: `${height}px`,
    margin: '0',
    overflow: 'hidden',
    borderRadius,
    clipPath: `inset(0 round ${borderRadius})`,
    contain: 'paint',
  });
  preview.querySelectorAll<HTMLElement>('.overflow-title, .today-item-content, button')
    .forEach((element) => {
      element.style.minWidth = '0';
      element.style.maxWidth = '100%';
      element.style.overflow = 'hidden';
    });
  preview.querySelectorAll<HTMLElement>('.overflow-title-measure').forEach((element) => {
    element.style.width = '100%';
    element.style.minWidth = '0';
    element.style.maxWidth = '100%';
    element.style.overflow = 'hidden';
    element.style.textOverflow = 'ellipsis';
    element.style.transform = 'none';
  });
  host.append(preview);
  document.body.append(host);

  const fallbackX = Math.min(20, Math.max(bounds.width / 2, 0));
  const fallbackY = Math.min(20, Math.max(bounds.height / 2, 0));
  const hasDragCoordinates = Number.isFinite(event.clientX) && Number.isFinite(event.clientY)
    && (event.clientX !== 0 || event.clientY !== 0);
  const offsetX = pointerOffset
    ? clamp(pointerOffset.x, 0, width)
    : hasDragCoordinates && bounds.width > 0
      ? clamp(event.clientX - bounds.left, 0, bounds.width)
      : fallbackX;
  const offsetY = pointerOffset
    ? clamp(pointerOffset.y, 0, height)
    : hasDragCoordinates && bounds.height > 0
      ? clamp(event.clientY - bounds.top, 0, bounds.height)
      : fallbackY;
  event.dataTransfer.setDragImage?.(preview, offsetX, offsetY);
  const removePreview = () => host.remove();
  if (typeof window.requestAnimationFrame === 'function') {
    window.requestAnimationFrame(removePreview);
  } else {
    window.setTimeout(removePreview, 0);
  }
}

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), max);
}
