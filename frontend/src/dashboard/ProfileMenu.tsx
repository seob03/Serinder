import { useEffect, useRef, useState } from 'react';
import { LogoutIcon, UserIcon } from './Icons';

interface ProfileMenuProps {
  email: string;
  onLogout(): Promise<void> | void;
}

export function ProfileMenu({ email, onLogout }: ProfileMenuProps) {
  const [open, setOpen] = useState(false);
  const openerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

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
    <button ref={openerRef} className="profile-row" type="button" aria-label="내정보 열기"
      aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
      <span className="profile-avatar"><UserIcon /></span>
      <span className="profile-email" title={email}>{email}</span>
    </button>
    {open && <div ref={menuRef} className="profile-popover" role="menu" aria-label="내정보">
      <span className="profile-popover-label">로그인 계정</span>
      <div className="profile-popover-divider" />
      <button className="profile-logout" role="menuitem" type="button" onClick={() => void onLogout()}>
        <LogoutIcon /><span>로그아웃</span>
      </button>
    </div>}
  </div>;
}
