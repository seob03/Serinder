import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { ProfileMenu } from './ProfileMenu';

it('opens user information from an email initial and logs out from the menu', () => {
  const onLogout = vi.fn();
  render(<ProfileMenu email="student@sejong.ac.kr" onLogout={onLogout} />);

  const opener = screen.getByRole('button', { name: '내정보 열기' });
  expect(opener).toHaveTextContent('S');
  expect(screen.queryByRole('menu', { name: '내정보' })).not.toBeInTheDocument();

  fireEvent.click(opener);
  expect(screen.getByRole('menu', { name: '내정보' })).toHaveTextContent('student@sejong.ac.kr');
  fireEvent.click(screen.getByRole('menuitem', { name: '로그아웃' }));
  expect(onLogout).toHaveBeenCalledOnce();
});

it('closes with Escape and restores focus to the avatar', () => {
  render(<ProfileMenu email="student@sejong.ac.kr" onLogout={vi.fn()} />);
  const opener = screen.getByRole('button', { name: '내정보 열기' });
  fireEvent.click(opener);
  screen.getByRole('menuitem', { name: '로그아웃' }).focus();

  fireEvent.keyDown(document, { key: 'Escape' });

  expect(screen.queryByRole('menu', { name: '내정보' })).not.toBeInTheDocument();
  expect(opener).toHaveFocus();
});
