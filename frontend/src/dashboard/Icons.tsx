import type { SVGProps } from 'react';

function Icon({ children, ...props }: SVGProps<SVGSVGElement>) {
  return <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>
    {children}
  </svg>;
}

export const FolderIcon = () => <Icon><path d="M3.5 6.5h6l2 2h9v9.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" /></Icon>;
export const EditIcon = () => <Icon><path d="m4 20 4.2-1 10.7-10.7-3.2-3.2L5 15.8z" /><path d="m13.8 7 3.2 3.2" /></Icon>;
export const TrashIcon = () => <Icon><path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5" /></Icon>;
export const UserIcon = () => <Icon><circle cx="12" cy="8" r="3.5" /><path d="M5 20c.8-4 3.1-6 7-6s6.2 2 7 6" /></Icon>;
export const ChevronIcon = ({ direction = 'right' }: { direction?: 'left' | 'right' | 'down' }) =>
  <Icon>{direction === 'down' ? <path d="m7 9 5 5 5-5" />
    : direction === 'left' ? <path d="m14.5 6-6 6 6 6" /> : <path d="m9.5 6 6 6-6 6" />}</Icon>;
export const LinkIcon = () => <Icon><path d="M10 14 14 10M8 16H6a4 4 0 0 1 0-8h3M16 8h2a4 4 0 1 1 0 8h-3" /></Icon>;
export const CloseIcon = () => <Icon><path d="m6 6 12 12M18 6 6 18" /></Icon>;
export const PinIcon = () => <Icon><path d="m9 4 6 0-.8 5 2.8 3H7l2.8-3z" /><path d="M12 12v8" /></Icon>;
export const StarIcon = ({ filled = false }: { filled?: boolean }) =>
  <Icon fill={filled ? 'currentColor' : 'none'}><path d="m12 3 2.7 5.5 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z" /></Icon>;
export const LogoutIcon = () => <Icon><path d="M10 5H5v14h5M14 8l4 4-4 4M18 12H9" /></Icon>;
