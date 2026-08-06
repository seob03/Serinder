import { useEffect, useMemo, useRef, useState } from 'react';
import type { TodoColor } from '../api/calendar';

interface TodoColorPaletteProps {
  palette: TodoColor[];
  value: string;
  name: string;
  onChange(color: string): void;
  onAddColor?(label: string, color: string): Promise<void> | void;
  onUpdateColor?(id: string, label: string, color: string): Promise<void> | void;
  onDeleteColor?(id: string): Promise<void> | void;
}

const HEX_PATTERN = /^#[0-9A-F]{6}$/;

export function TodoColorPalette({
  palette, value, name, onChange, onAddColor, onUpdateColor, onDeleteColor,
}: TodoColorPaletteProps) {
  const colors = useMemo(() => {
    if (!value || palette.some((entry) => entry.color.toUpperCase() === value.toUpperCase())) return palette;
    return [...palette, {
      id: `current-${value}`, label: '현재 색상', color: value.toUpperCase(), displayOrder: palette.length,
    }];
  }, [palette, value]);
  const [editingId, setEditingId] = useState<string | 'new' | null>(null);
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [label, setLabel] = useState('');
  const [hex, setHex] = useState('#7B2336');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState(false);
  const noticeTimer = useRef<number | null>(null);

  useEffect(() => () => {
    if (noticeTimer.current !== null) window.clearTimeout(noticeTimer.current);
  }, []);

  function beginAdd() {
    setEditingId('new');
    setOpenMenuId(null);
    setLabel('');
    setHex('#7B2336');
    setError('');
  }

  function beginEdit(color: TodoColor) {
    setEditingId(color.id);
    setOpenMenuId(null);
    setLabel(color.label);
    setHex(color.color);
    setError('');
  }

  function showMinimumNotice() {
    setNotice('색상은 최소 1개가 있어야 해요.');
    if (noticeTimer.current !== null) window.clearTimeout(noticeTimer.current);
    noticeTimer.current = window.setTimeout(() => setNotice(''), 2200);
  }

  async function remove(color: TodoColor) {
    setOpenMenuId(null);
    if (palette.length <= 1) {
      showMinimumNotice();
      return;
    }
    try {
      await onDeleteColor?.(color.id);
    } catch {
      setError('색상을 삭제하지 못했습니다. 다시 시도해 주세요.');
    }
  }

  async function submit() {
    const normalizedLabel = label.trim();
    const normalizedHex = hex.trim().toUpperCase();
    if (!normalizedLabel) {
      setError('색상 이름을 입력해 주세요.');
      return;
    }
    if (!HEX_PATTERN.test(normalizedHex)) {
      setError('#RRGGBB 형식으로 입력해 주세요.');
      return;
    }
    if (palette.some((entry) => entry.id !== editingId
      && entry.color.toUpperCase() === normalizedHex)) {
      setError('이미 추가한 색상입니다.');
      return;
    }
    setPending(true);
    setError('');
    try {
      if (editingId === 'new') {
        await onAddColor?.(normalizedLabel, normalizedHex);
      } else if (editingId) {
        const previous = palette.find((entry) => entry.id === editingId);
        await onUpdateColor?.(editingId, normalizedLabel, normalizedHex);
        if (previous?.color.toUpperCase() === value.toUpperCase()) onChange(normalizedHex);
      }
      setEditingId(null);
    } catch {
      setError('색상을 저장하지 못했습니다. 다시 시도해 주세요.');
    } finally {
      setPending(false);
    }
  }

  return <div className="named-color-palette">
    <div className="named-color-list">
      {colors.map((option) => <div className="named-color-item" key={option.id}>
        {editingId === option.id ? <ColorEditor label={label} hex={hex} pending={pending}
          submitLabel="수정 완료" error={error}
          onLabel={setLabel} onHex={setHex} onCancel={() => setEditingId(null)} onSubmit={submit} /> : <>
          <label className="named-color-choice">
            <input type="radio" name={name} aria-label={`${option.label} 색상`} value={option.color}
              checked={value.toUpperCase() === option.color.toUpperCase()}
              onChange={() => onChange(option.color)} />
            <span className="named-color-swatch" style={{ background: option.color }} aria-hidden="true" />
            <span className="named-color-label">{option.label}</span>
            <span className="named-color-hex">{option.color}</span>
          </label>
          {!option.id.startsWith('current-') && <div className="named-color-actions">
            <button className="icon-button named-color-menu-button" type="button"
              aria-label={`${option.label} 옵션`} aria-expanded={openMenuId === option.id}
              onClick={() => setOpenMenuId((current) => current === option.id ? null : option.id)}>•••</button>
            {openMenuId === option.id && <div className="named-color-menu" role="menu">
              <button type="button" onClick={() => beginEdit(option)}>수정</button>
              <button type="button" onClick={() => void remove(option)}>삭제</button>
            </div>}
          </div>}
        </>}
      </div>)}
    </div>
    {editingId === 'new' ? <ColorEditor label={label} hex={hex} pending={pending}
      submitLabel="추가 완료" error={error}
      onLabel={setLabel} onHex={setHex} onCancel={() => setEditingId(null)} onSubmit={submit} />
      : <button className="named-color-add" type="button" aria-label="색상 추가" onClick={beginAdd}>＋</button>}
    {notice && <div className="palette-toast" role="status">{notice}</div>}
    {editingId === null && error && <p className="form-error" role="alert">{error}</p>}
  </div>;
}

function ColorEditor({
  label, hex, pending, submitLabel, error, onLabel, onHex, onCancel, onSubmit,
}: {
  label: string;
  hex: string;
  pending: boolean;
  submitLabel: string;
  error: string;
  onLabel(value: string): void;
  onHex(value: string): void;
  onCancel(): void;
  onSubmit(): void;
}) {
  return <div className="named-color-editor">
    <label className="named-color-name">색상 이름
      <input aria-label="색상 이름" maxLength={100} placeholder="예: 운영체제, 시험 준비"
        value={label} onChange={(event) => onLabel(event.target.value)} autoFocus />
    </label>
    <label className="named-color-picker">색상 선택
      <input aria-label="색상 선택" type="color"
        value={HEX_PATTERN.test(hex.toUpperCase()) ? hex : '#7B2336'}
        onChange={(event) => onHex(event.target.value.toUpperCase())} />
    </label>
    <label className="named-color-hex-input">HEX 색상
      <input aria-label="HEX 색상" value={hex}
        onChange={(event) => onHex(event.target.value.toUpperCase())} />
    </label>
    <div className="named-color-editor-actions">
      <button className="quiet-button" type="button" disabled={pending} onClick={onCancel}>취소</button>
      <button className="primary-button" type="button" disabled={pending} onClick={onSubmit}>{submitLabel}</button>
    </div>
    {error && <p className="form-error" role="alert">{error}</p>}
  </div>;
}
