import { Fragment, useMemo, useRef, useState, type DragEvent } from 'react';
import { createPortal } from 'react-dom';
import type { TodoColor } from '../api/calendar';
import { reorderAtInsertionIndex } from '../dashboard/reorderPreview';

interface TodoColorPaletteProps {
  palette: TodoColor[];
  value: string;
  name: string;
  onChange(color: string): void;
  onAddColor?(color: string): Promise<void> | void;
  onDeleteColor?(id: string): Promise<void> | void;
  onReorderColors?(ids: string[]): Promise<void> | void;
}

const HEX_PATTERN = /^#[0-9A-F]{6}$/;

export function TodoColorPalette({
  palette, value, name, onChange, onAddColor, onDeleteColor, onReorderColors,
}: TodoColorPaletteProps) {
  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [activeInsertion, setActiveInsertion] = useState<number | null>(null);
  const colors = useMemo(() => {
    if (!value || palette.some((entry) => entry.color.toUpperCase() === value.toUpperCase())) return palette;
    return [...palette, {
      id: `current-${value}`, color: value.toUpperCase(), builtIn: true, displayOrder: palette.length,
    }];
  }, [palette, value]);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(false);
  const [hex, setHex] = useState('#7B2336');
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const swatchesRef = useRef<HTMLDivElement>(null);
  const dragCenters = useRef<Array<{ id: string; centerX: number; centerY: number }>>([]);

  async function submitColor() {
    const normalized = hex.trim().toUpperCase();
    if (!HEX_PATTERN.test(normalized)) {
      setError('#RRGGBB 형식으로 입력해 주세요.');
      return;
    }
    if (palette.some((entry) => entry.color.toUpperCase() === normalized)) {
      setError('이미 추가한 색상입니다.');
      return;
    }
    setPending(true);
    try {
      await onAddColor?.(normalized);
      setAdding(false);
      setError('');
    } catch {
      setError('색상을 추가하지 못했습니다. 다시 시도해 주세요.');
    } finally {
      setPending(false);
    }
  }

  function captureCenters(sourceId: string) {
    dragCenters.current = Array.from(
      swatchesRef.current?.querySelectorAll<HTMLElement>('[data-color-id]') ?? [],
    ).filter((entry) => entry.dataset.colorId !== sourceId)
      .map((entry) => {
        const bounds = entry.getBoundingClientRect();
        return {
          id: entry.dataset.colorId!,
          centerX: bounds.left + bounds.width / 2,
          centerY: bounds.top + bounds.height / 2,
        };
      });
  }

  function insertionFromPointer(clientX: number, clientY: number) {
    if (!draggedId) return null;
    const rows = dragCenters.current.reduce<Array<{
      centerY: number;
      startIndex: number;
      entries: typeof dragCenters.current;
    }>>((result, entry, index) => {
      const row = result.at(-1);
      if (!row || Math.abs(row.centerY - entry.centerY) > 4) {
        result.push({ centerY: entry.centerY, startIndex: index, entries: [entry] });
      } else {
        row.entries.push(entry);
      }
      return result;
    }, []);
    const row = rows.reduce((nearest, candidate) =>
      !nearest || Math.abs(candidate.centerY - clientY) < Math.abs(nearest.centerY - clientY)
        ? candidate : nearest, rows[0]);
    if (!row) return null;
    const withinRow = row.entries.findIndex((entry) => clientX < entry.centerX);
    const finalIndex = row.startIndex + (withinRow < 0 ? row.entries.length : withinRow);
    const sourceIndex = colors.findIndex((entry) => entry.id === draggedId);
    return finalIndex + (sourceIndex < finalIndex ? 1 : 0);
  }

  function finishReorder(renderedInsertionIndex = activeInsertion) {
    if (!draggedId || !onReorderColors) return;
    const sourceIndex = palette.findIndex((entry) => entry.id === draggedId);
    if (sourceIndex < 0) return;
    const ids = reorderAtInsertionIndex(
      palette, draggedId, renderedInsertionIndex ?? sourceIndex,
    ).map((entry) => entry.id);
    void onReorderColors(ids);
    setActiveInsertion(null);
    setDraggedId(null);
  }

  function useColorDragPreview(event: DragEvent, color: string) {
    const preview = document.createElement('span');
    preview.className = 'palette-drag-preview';
    preview.style.background = color;
    document.body.appendChild(preview);
    event.dataTransfer.setDragImage?.(preview, 14, 14);
    requestAnimationFrame(() => preview.remove());
  }

  return <>
    <div className="todo-palette-toolbar">
      <div ref={swatchesRef} className="todo-palette-swatches"
        onDragOver={(event) => {
          if (!draggedId) return;
          event.preventDefault();
          const insertionIndex = insertionFromPointer(event.clientX, event.clientY);
          if (insertionIndex !== null) setActiveInsertion(insertionIndex);
        }}
        onDrop={(event) => {
          if (!draggedId) return;
          event.preventDefault();
          finishReorder();
        }}>
        {colors.map((option, index) => <Fragment key={option.id}>
          {editing && <ColorDropSlot insertionIndex={index} activeInsertion={activeInsertion}
            draggedId={draggedId} onActivate={setActiveInsertion} onDrop={finishReorder} />}
          <span className={`todo-palette-entry${draggedId === option.id ? ' is-drag-source' : ''}`}
            data-color-id={option.id}>
          <label title={option.color}>
            <input type="radio" name={name} aria-label={`${option.color} 색상`} value={option.color}
              checked={value.toUpperCase() === option.color.toUpperCase()}
              onChange={() => onChange(option.color)} />
            <span style={{ '--todo-color': option.color } as React.CSSProperties} />
          </label>
          {editing && !option.id.startsWith('current-') && <span
            className="palette-edit-swatch" draggable
            aria-label={`${option.color} 색상 이동`}
            onDragStart={(event: DragEvent) => {
              setDraggedId(option.id);
              setActiveInsertion(index);
              captureCenters(option.id);
              useColorDragPreview(event, option.color);
              event.dataTransfer.setData('text/plain', option.id);
              event.dataTransfer.effectAllowed = 'move';
            }}
            onDragEnd={() => {
              setDraggedId(null);
              setActiveInsertion(null);
            }}>
            {!option.builtIn && <button type="button" aria-label={`${option.color} 색상 삭제`}
              onClick={() => void onDeleteColor?.(option.id)}>×</button>}
          </span>}
          </span>
          {editing && index === colors.length - 1 && <ColorDropSlot insertionIndex={colors.length}
            activeInsertion={activeInsertion} draggedId={draggedId}
            onActivate={setActiveInsertion} onDrop={finishReorder} />}
        </Fragment>)}
        <button className="palette-add-button" type="button" aria-label="커스텀 색상 추가"
          onClick={() => { setHex('#7B2336'); setError(''); setAdding(true); }}>+</button>
      </div>
      <button className={`quiet-button palette-edit-button${editing ? ' active' : ''}`} type="button"
        onClick={() => setEditing((current) => !current)}>색상 편집</button>
    </div>
    {adding && createPortal(
      <div className="confirm-backdrop">
        <section className="confirm-dialog color-dialog" role="dialog" aria-modal="true"
          aria-label="커스텀 색상 추가">
          <h2>커스텀 색상 추가</h2>
          <div className="custom-color-inputs">
            <input aria-label="색상 선택" type="color" value={HEX_PATTERN.test(hex.toUpperCase()) ? hex : '#7B2336'}
              onChange={(event) => { setHex(event.target.value.toUpperCase()); setError(''); }} />
            <label>HEX 색상<input aria-label="HEX 색상" value={hex}
              onChange={(event) => { setHex(event.target.value.toUpperCase()); setError(''); }} /></label>
          </div>
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="confirm-dialog-actions">
            <button className="quiet-button" type="button" disabled={pending}
              onClick={() => setAdding(false)}>취소</button>
            <button className="primary-button" type="button" disabled={pending}
              onClick={() => void submitColor()}>{pending ? '추가 중…' : '색상 추가'}</button>
          </div>
        </section>
      </div>,
      document.body,
    )}
  </>;
}

function ColorDropSlot({
  insertionIndex, activeInsertion, draggedId, onActivate, onDrop,
}: {
  insertionIndex: number;
  activeInsertion: number | null;
  draggedId: string | null;
  onActivate(insertionIndex: number): void;
  onDrop(insertionIndex: number): void;
}) {
  const active = activeInsertion === insertionIndex;
  return <span className={`palette-drop-slot${active ? ' is-drop-gap' : ''}`}
    aria-label={`${insertionIndex + 1}번째 색상 위치`}
    data-visible={Boolean(draggedId)} data-gap-open={active}
    onDragEnter={(event) => {
      if (!draggedId) return;
      event.preventDefault();
      event.stopPropagation();
      onActivate(insertionIndex);
    }}
    onDragOver={(event) => {
      event.preventDefault();
      event.stopPropagation();
      event.dataTransfer.dropEffect = 'move';
    }}
    onDrop={(event) => {
      event.preventDefault();
      event.stopPropagation();
      onDrop(activeInsertion ?? insertionIndex);
    }} />;
}
