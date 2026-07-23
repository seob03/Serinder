import { useEffect, useRef } from 'react';
import type { CalendarItem } from '../api/calendar';
import { TrashIcon } from './Icons';

interface ItemContextMenuProps {
  item: CalendarItem;
  x: number;
  y: number;
  onRequestDelete(item: CalendarItem): void;
  onClose(): void;
}

export function ItemContextMenu({ item, x, y, onRequestDelete, onClose }: ItemContextMenuProps) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function pointer(event: PointerEvent) {
      if (event.target instanceof Node && !ref.current?.contains(event.target)) onClose();
    }
    function key(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose();
    }
    document.addEventListener('pointerdown', pointer);
    document.addEventListener('keydown', key);
    return () => {
      document.removeEventListener('pointerdown', pointer);
      document.removeEventListener('keydown', key);
    };
  }, [onClose]);

  return <div ref={ref} className="item-context-menu" role="menu" aria-label={`${item.title} 메뉴`}
    style={{ left: Math.min(x, window.innerWidth - 180), top: Math.min(y, window.innerHeight - 70) }}>
    <button role="menuitem" type="button" onClick={() => onRequestDelete(item)}>
      <TrashIcon /> 삭제
    </button>
  </div>;
}
