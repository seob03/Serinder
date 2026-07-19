import { useEffect, useRef, type ReactNode } from 'react';

interface WeeklyItemDialogProps {
  label: string;
  returnFocusLabel?: string;
  onClose(): void;
  children: ReactNode;
}

const focusableSelector = [
  'button:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[href]',
  '[tabindex]:not([tabindex="-1"])',
].join(',');

export function WeeklyItemDialog({ label, returnFocusLabel, onClose, children }: WeeklyItemDialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const dialog = dialogRef.current;
    dialog?.querySelector<HTMLElement>(focusableSelector)?.focus();

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== 'Tab' || !dialog) return;
      const controls = Array.from(dialog.querySelectorAll<HTMLElement>(focusableSelector));
      if (controls.length === 0) return;
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (!dialog.contains(document.activeElement)) {
        event.preventDefault();
        first.focus();
      } else if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      window.setTimeout(() => {
        if (returnFocus?.isConnected) returnFocus.focus();
        else if (returnFocusLabel) Array.from(document.querySelectorAll<HTMLElement>('[aria-label]'))
          .find((element) => element.getAttribute('aria-label') === returnFocusLabel)?.focus();
      }, 0);
    };
  }, [returnFocusLabel]);

  return <div className="weekly-dialog-backdrop" onMouseDown={(event) => {
    if (event.target === event.currentTarget) onClose();
  }}>
    <div ref={dialogRef} className="weekly-item-dialog" role="dialog" aria-modal="true" aria-label={label}>
      {children}
    </div>
  </div>;
}
