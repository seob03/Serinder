import { useMemo, useState, type DragEvent } from 'react';
import { createPortal } from 'react-dom';
import type { TodoColor } from '../api/calendar';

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
  const [draggedId, setDraggedId] = useState<string | null>(null);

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

  function reorder(targetId: string) {
    if (!draggedId || draggedId === targetId || !onReorderColors) return;
    const ids = palette.map((entry) => entry.id);
    const sourceIndex = ids.indexOf(draggedId);
    const targetIndex = ids.indexOf(targetId);
    if (sourceIndex < 0 || targetIndex < 0) return;
    ids.splice(sourceIndex, 1);
    ids.splice(targetIndex, 0, draggedId);
    void onReorderColors(ids);
    setDraggedId(null);
  }

  return <>
    <div className="todo-palette-toolbar">
      <div className="todo-palette-swatches">
        {colors.map((option) => <span className="todo-palette-entry" key={option.id}>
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
              event.dataTransfer.setData('text/plain', option.id);
              event.dataTransfer.effectAllowed = 'move';
            }}
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => { event.preventDefault(); reorder(option.id); }}>
            {!option.builtIn && <button type="button" aria-label={`${option.color} 색상 삭제`}
              onClick={() => void onDeleteColor?.(option.id)}>×</button>}
          </span>}
        </span>)}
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
