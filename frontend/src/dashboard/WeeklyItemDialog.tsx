import { useEffect, useRef, type ReactNode } from 'react';

interface WeeklyItemDialogProps {
  label: string;
  className?: string;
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

export function WeeklyItemDialog({ label, className, returnFocusLabel, onClose, children }: WeeklyItemDialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);
  const restoreTimerRef = useRef<number | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (restoreTimerRef.current !== null) {
      window.clearTimeout(restoreTimerRef.current);
      restoreTimerRef.current = null;
    }
    if (!returnFocusRef.current && document.activeElement instanceof HTMLElement
      && !dialog?.contains(document.activeElement)) returnFocusRef.current = document.activeElement;
    dialog?.querySelector<HTMLElement>(focusableSelector)?.focus();

    // Isolate every sibling branch up to body, including navigation outside this workspace.
    const background: Array<{ element: HTMLElement; wasInert: boolean }> = [];
    let branch = dialog?.parentElement;
    while (branch?.parentElement) {
      for (const sibling of Array.from(branch.parentElement.children)) {
        if (sibling === branch || !(sibling instanceof HTMLElement)) continue;
        background.push({ element: sibling, wasInert: sibling.hasAttribute('inert') });
        sibling.setAttribute('inert', '');
      }
      if (branch.parentElement === document.body) break;
      branch = branch.parentElement;
    }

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
      background.forEach(({ element, wasInert }) => {
        if (!wasInert) element.removeAttribute('inert');
      });
      restoreTimerRef.current = window.setTimeout(() => {
        if (returnFocusRef.current?.isConnected) returnFocusRef.current.focus();
        else if (returnFocusLabel) Array.from(document.querySelectorAll<HTMLElement>('[aria-label]'))
          .find((element) => element.getAttribute('aria-label') === returnFocusLabel)?.focus();
        restoreTimerRef.current = null;
      }, 0);
    };
  }, [returnFocusLabel]);

  return <div className={`weekly-dialog-backdrop${className ? ` ${className}` : ''}`} onMouseDown={(event) => {
    if (event.target === event.currentTarget) onClose();
  }}>
    <div ref={dialogRef} className="weekly-item-dialog" role="dialog" aria-modal="true" aria-label={label}>
      {children}
    </div>
  </div>;
}
