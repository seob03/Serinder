import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { ItemDetail } from './ItemDetail';

const item: CalendarItem = {
  type: 'IMPORTED_EVENT', id: 'event-1', title: '과제', startsAt: '2026-07-20T00:00:00Z',
  originalStartsAt: '2026-07-19T00:00:00Z', endsAt: '2026-07-26T15:00:00Z',
  allDay: true, completed: false, completedAt: null, color: '#2563EB', courseId: 'course-1',
  courseName: '자료구조', important: false, folderId: null, folderName: null, displayOrder: 0, displayOrderByDate: {},
};

it('closes the detail from the single confirmation action', () => {
  const onClose = vi.fn();
  render(<ItemDetail item={item} onToggleImportant={vi.fn()} onClose={onClose} />);
  expect(screen.queryByLabelText('메모')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '닫기' })).not.toBeInTheDocument();
  expect(screen.queryByText('카드 모서리에 별로 표시해요.')).not.toBeInTheDocument();
  expect(screen.getByText('중요 일정')).toHaveClass('important-toggle-label');
  expect(screen.getByLabelText('중요 일정').closest('label')?.querySelector('.important-toggle-switch'))
    .toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '확인' }));
  expect(onClose).toHaveBeenCalledOnce();
});

it('shows the original start, deadline, and deadline status without a placement-date field', () => {
  render(<ItemDetail item={item} onToggleImportant={vi.fn()} onClose={vi.fn()} />);
  expect(screen.queryByLabelText('일정 날짜')).not.toBeInTheDocument();
  expect(screen.getByText('07/19')).toBeInTheDocument();
  expect(screen.getByText('07/26')).toBeInTheDocument();
  expect(screen.getByLabelText('일정 제목')).toBeDisabled();
  expect(screen.getByLabelText('일정 제목').closest('label')).toHaveClass('readonly-field');
  expect(screen.getByLabelText('강좌')).toBeDisabled();
  expect(screen.queryByText('수정 불가')).not.toBeInTheDocument();
});

it('explains a failed importance update without creating an unhandled rejection', async () => {
  render(<ItemDetail item={item} onToggleImportant={vi.fn().mockRejectedValue(new Error('failed'))}
    onClose={vi.fn()} />);
  fireEvent.click(screen.getByRole('checkbox', { name: '중요 일정' }));
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('중요 상태를 저장하지 못했습니다'));
});

it('changes the whole course color from the imported event detail palette', () => {
  const onChangeCourseColor = vi.fn();
  render(<ItemDetail item={item} onToggleImportant={vi.fn()}
    onChangeCourseColor={onChangeCourseColor} onClose={vi.fn()} />);

  expect(document.querySelector('input[type="color"]')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '기본 색상 2 색상 선택 열기' }));
  fireEvent.click(screen.getByRole('option', { name: '기본 색상 1 색상 선택' }));
  expect(onChangeCourseColor).toHaveBeenCalledWith('course-1', '#7B2336');
});
