import { useEffect, useMemo, useRef, useState } from 'react';
import type { TodoColor } from '../api/calendar';
import { ChevronIcon } from '../dashboard/Icons';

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
const COLOR_RECOMMENDATIONS = [
  '#2563EB', '#16A34A', '#D97706', '#9333EA',
  '#DB2777', '#0891B2', '#EA580C', '#4F46E5',
];

export function TodoColorPalette({
  palette, value, name, onChange, onAddColor, onUpdateColor, onDeleteColor,
}: TodoColorPaletteProps) {
  const selectedColor = useMemo(() => {
    const active = palette.find((entry) => entry.color.toUpperCase() === value.toUpperCase());
    return active ?? {
      id: `current-${value}`, label: '현재 색상', color: value.toUpperCase(), displayOrder: palette.length,
    };
  }, [palette, value]);
  const rootRef = useRef<HTMLDivElement>(null);
  const [panelOpen, setPanelOpen] = useState(false);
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

  useEffect(() => {
    if (!panelOpen) return undefined;
    function closeOnOutsidePointer(event: PointerEvent) {
      if (!rootRef.current?.contains(event.target as Node)) closePanel();
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') closePanel();
    }
    document.addEventListener('pointerdown', closeOnOutsidePointer);
    document.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsidePointer);
      document.removeEventListener('keydown', closeOnEscape);
    };
  }, [panelOpen]);

  function closePanel() {
    setPanelOpen(false);
    setEditingId(null);
    setOpenMenuId(null);
    setError('');
  }

  function beginAdd() {
    setEditingId('new');
    setOpenMenuId(null);
    setLabel('');
    const available = COLOR_RECOMMENDATIONS.filter((candidate) =>
      !palette.some((entry) => entry.color.toUpperCase() === candidate));
    const recommendations = available.length > 0 ? available : COLOR_RECOMMENDATIONS;
    setHex(recommendations[Math.floor(Math.random() * recommendations.length)]);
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

  return <div ref={rootRef} className="named-color-palette">
    <button className="named-color-trigger" type="button"
      aria-label={`${selectedColor.label} 색상 선택 열기`}
      aria-expanded={panelOpen} aria-controls={`${name}-palette`}
      onClick={() => setPanelOpen((open) => !open)}>
      <span className="named-color-swatch" style={{ background: selectedColor.color }} aria-hidden="true" />
      <span className="named-color-label">{selectedColor.label}</span>
      <span className="named-color-hex">{selectedColor.color}</span>
      <span className="named-color-chevron" aria-hidden="true"><ChevronIcon direction="down" /></span>
    </button>
    {panelOpen && <div className="named-color-popover">
      <div className="named-color-list" id={`${name}-palette`} role="listbox" aria-label="할 일 색상 선택">
        {palette.map((option) => <div
          className={`named-color-item${editingId === option.id ? ' named-color-item-editor' : ''}`}
          key={option.id}>
          {editingId === option.id ? <ColorEditor label={label} hex={hex} pending={pending}
            submitLabel="수정 완료" error={error}
            onLabel={setLabel} onHex={setHex} onCancel={() => setEditingId(null)} onSubmit={submit} /> : <>
            <button className="named-color-choice" type="button" role="option"
              aria-label={`${option.label} 색상 선택`}
              aria-selected={value.toUpperCase() === option.color.toUpperCase()}
              onClick={() => {
                onChange(option.color);
                closePanel();
              }}>
            <span className="named-color-swatch" style={{ background: option.color }} aria-hidden="true" />
            <span className="named-color-label">{option.label}</span>
            <span className="named-color-hex">{option.color}</span>
            </button>
            <div className="named-color-actions">
            <button className="icon-button named-color-menu-button" type="button"
              aria-label={`${option.label} 옵션`} aria-expanded={openMenuId === option.id}
              onClick={() => setOpenMenuId((current) => current === option.id ? null : option.id)}>•••</button>
            {openMenuId === option.id && <div className="named-color-menu" role="menu">
              <button type="button" onClick={() => beginEdit(option)}>수정</button>
              <button type="button" onClick={() => void remove(option)}>삭제</button>
            </div>}
            </div>
          </>}
        </div>)}
        {editingId === 'new' && <div className="named-color-item named-color-item-editor">
          <ColorEditor label={label} hex={hex} pending={pending}
            submitLabel="추가 완료" error={error}
            onLabel={setLabel} onHex={setHex} onCancel={() => setEditingId(null)} onSubmit={submit} />
        </div>}
        {editingId !== 'new' && <button className="named-color-add-card" type="button"
          aria-label="색상 추가하기" onClick={beginAdd}>
          <span aria-hidden="true">＋</span>
          <span>색상 추가하기</span>
        </button>}
      </div>
    </div>}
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
    <label className="named-color-picker" aria-label="색상 선택">
      <span className="named-color-editor-swatch"
        style={{ background: HEX_PATTERN.test(hex.toUpperCase()) ? hex : '#7B2336' }} />
      <input aria-label="색상 선택" type="color"
        value={HEX_PATTERN.test(hex.toUpperCase()) ? hex : '#7B2336'}
        onChange={(event) => onHex(event.target.value.toUpperCase())} />
    </label>
    <input className="named-color-name-input" aria-label="색상 이름" maxLength={100}
      placeholder="예: 운영체제, 시험 준비" value={label}
      onChange={(event) => onLabel(event.target.value)} autoFocus />
    <div className="named-color-editor-actions">
      <button className="quiet-button" type="button" disabled={pending} onClick={onCancel}>취소</button>
      <button className="primary-button" type="button" disabled={pending} onClick={onSubmit}>{submitLabel}</button>
    </div>
    {error && <p className="form-error" role="alert">{error}</p>}
  </div>;
}
