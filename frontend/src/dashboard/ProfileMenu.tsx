import { useEffect, useRef, useState } from 'react';

interface ProfileMenuProps {
  email: string;
  onLogout(): Promise<void> | void;
}

export function ProfileMenu({ email, onLogout }: ProfileMenuProps) {
  const [open, setOpen] = useState(false);
  const openerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const initial = email.trim().charAt(0).toUpperCase() || '?';

  function close(restoreFocus = true) {
    setOpen(false);
    if (restoreFocus) openerRef.current?.focus();
  }

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      const target = event.target;
      if (target instanceof Node && !menuRef.current?.contains(target) && !openerRef.current?.contains(target)) close(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      close();
    }
    document.addEventListener('pointerdown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  return <div className="profile-menu">
    <button ref={openerRef} className="profile-avatar" type="button" aria-label="내정보 열기"
      aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
      {initial}
    </button>
    {open && <div ref={menuRef} className="profile-popover" role="menu" aria-label="내정보">
      <span className="profile-email">{email}</span>
      <button role="menuitem" type="button" onClick={() => void onLogout()}>로그아웃</button>
    </div>}
  </div>;
}
