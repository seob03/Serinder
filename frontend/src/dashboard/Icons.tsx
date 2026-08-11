import type { SVGProps } from 'react';

function Icon({ children, ...props }: SVGProps<SVGSVGElement>) {
  return <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>
    {children}
  </svg>;
}

export const FolderIcon = () => <Icon><path d="M3.5 6.5h6l2 2h9v9.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" /></Icon>;
export const ArchiveIcon = () => <Icon><path d="M4 7h16v13H4zM3 4h18v3H3zM9 11h6" /></Icon>;
export const RepeatIcon = () => <Icon><path d="M17 2l3 3-3 3" /><path d="M4 11V9a4 4 0 0 1 4-4h12" /><path d="m7 22-3-3 3-3" /><path d="M20 13v2a4 4 0 0 1-4 4H4" /></Icon>;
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
export const CalendarIcon = () => <Icon><rect x="3.5" y="5" width="17" height="15" rx="2" /><path d="M8 3v4M16 3v4M3.5 9.5h17" /></Icon>;
export const SchedulerIcon = () => <Icon><path d="M5 3v3M19 3v3M3.5 8h17v12h-17z" /><path d="M8 11v6M12 11v6M16 11v6" /></Icon>;
export const NoticeIcon = () => <Icon><path d="M5 4h14v16H5zM8 8h8M8 12h8M8 16h5" /></Icon>;
export const AiIcon = () => <Icon><path d="m12 3 1.4 4.1L17.5 8.5l-4.1 1.4L12 14l-1.4-4.1-4.1-1.4 4.1-1.4zM18.5 14l.7 2.3 2.3.7-2.3.7-.7 2.3-.7-2.3-2.3-.7 2.3-.7z" /></Icon>;
export const ConnectionsIcon = () => <Icon><path d="M8 7V4M16 7V4M6 7h12v4a6 6 0 0 1-12 0zM12 17v3" /></Icon>;
