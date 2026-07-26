import { createPortal } from 'react-dom';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  pending?: boolean;
  onConfirm(): void;
  onCancel(): void;
}

export function ConfirmDialog({
  open, title, message, confirmLabel = '삭제', pending = false, onConfirm, onCancel,
}: ConfirmDialogProps) {
  if (!open) return null;

  return createPortal(
    <div className="confirm-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onCancel();
    }}>
      <section className="confirm-dialog" role="dialog" aria-modal="true" aria-label={title}>
        <h2>{title}</h2>
        <p>{message}</p>
        <div className="confirm-dialog-actions">
          <button className="quiet-button" type="button" disabled={pending} onClick={onCancel}>취소</button>
          <button className="danger-button" type="button" disabled={pending} onClick={onConfirm}>
            {confirmLabel}
          </button>
        </div>
      </section>
    </div>,
    document.body,
  );
}
