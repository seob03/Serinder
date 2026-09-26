import { useEffect, useRef } from 'react';
import type { CalendarItem } from '../api/calendar';
import { ArchiveIcon, TrashIcon } from './Icons';

interface ItemContextMenuProps {
  item: CalendarItem;
  x: number;
  y: number;
  onRequestDelete(item: CalendarItem): void;
  onArchive(item: CalendarItem): void;
  onRestore(item: CalendarItem): void;
  onClose(): void;
}

export function ItemContextMenu({ item, x, y, onRequestDelete, onArchive, onRestore, onClose }: ItemContextMenuProps) {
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
    style={{ left: Math.min(x, window.innerWidth - 180), top: Math.min(y, window.innerHeight - 110) }}>
    {!item.inLibrary && <button className="archive-action" role="menuitem" type="button"
      onClick={() => onArchive(item)}>
      <ArchiveIcon /> 보관
    </button>}
    {item.inLibrary && <button className="archive-action" role="menuitem" type="button"
      onClick={() => onRestore(item)}>
      <ArchiveIcon /> 보관 해제
    </button>}
    {item.type === 'PERSONAL_TODO' && <button className="delete-action" role="menuitem" type="button"
      onClick={() => onRequestDelete(item)}>
      <TrashIcon /> 삭제
    </button>}
  </div>;
}
