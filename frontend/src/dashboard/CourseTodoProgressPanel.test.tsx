import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { getCourseTodoProgress } from '../api/calendar';
import { CourseTodoProgressPanel } from './CourseTodoProgressPanel';

vi.mock('../api/calendar', () => ({
  getCourseTodoProgress: vi.fn(),
}));

beforeEach(() => {
  vi.mocked(getCourseTodoProgress).mockReset();
});

it('shows completion counts for imported and personal Todos grouped by course', async () => {
  vi.mocked(getCourseTodoProgress).mockResolvedValue([
    {
      courseId: '10', courseName: '동양고전강독2',
      totalCount: 7, completedCount: 5, completionRate: 71.4,
    },
    {
      courseId: null, courseName: '컴퓨터네트워크',
      totalCount: 2, completedCount: 1, completionRate: 50,
    },
  ]);

  render(<CourseTodoProgressPanel onConnect={vi.fn()} refreshKey={0} />);

  expect(await screen.findByRole('heading', { name: '지금 할 일' })).toBeInTheDocument();
  expect(screen.getByText('현재 수강 가능하거나 이번 주에 마감되는 Todo')).toBeInTheDocument();
  expect(screen.getByText('9개 중 6개 완료')).toBeInTheDocument();
  expect(screen.getByText('동양고전강독2')).toBeInTheDocument();
  expect(screen.getByText('컴퓨터네트워크')).toBeInTheDocument();
  expect(screen.getByText('5 / 7 완료')).toBeInTheDocument();
  expect(screen.getByText('1 / 2 완료')).toBeInTheDocument();
  expect(screen.getByRole('progressbar', { name: '동양고전강독2 Todo 진행도' }))
    .toHaveAttribute('aria-valuenow', '71.4');
  expect(screen.getByText('71.4%')).toBeInTheDocument();
});

it('offers eCampus schedule connection when there are no classified Todos', async () => {
  vi.mocked(getCourseTodoProgress).mockResolvedValue([]);
  const onConnect = vi.fn();

  render(<CourseTodoProgressPanel onConnect={onConnect} refreshKey={0} />);

  expect(await screen.findByText('지금 해야 할 Todo가 없어요')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연동하기' }));
  expect(onConnect).toHaveBeenCalledTimes(1);
});

it('reloads progress when Todo data changes', async () => {
  vi.mocked(getCourseTodoProgress)
    .mockResolvedValueOnce([])
    .mockResolvedValueOnce([{
      courseId: '10', courseName: '현대예술의이해',
      totalCount: 1, completedCount: 1, completionRate: 100,
    }]);
  const { rerender } = render(
    <CourseTodoProgressPanel onConnect={vi.fn()} refreshKey={0} />,
  );
  await screen.findByText('지금 해야 할 Todo가 없어요');

  rerender(<CourseTodoProgressPanel onConnect={vi.fn()} refreshKey={1} />);

  expect(await screen.findByText('현대예술의이해')).toBeInTheDocument();
  expect(getCourseTodoProgress).toHaveBeenCalledTimes(2);
});

it('allows a failed request to be retried', async () => {
  vi.mocked(getCourseTodoProgress)
    .mockRejectedValueOnce(new Error('network'))
    .mockResolvedValueOnce([]);
  render(<CourseTodoProgressPanel onConnect={vi.fn()} refreshKey={0} />);

  fireEvent.click(await screen.findByRole('button', { name: '다시 불러오기' }));

  expect(await screen.findByText('지금 해야 할 Todo가 없어요')).toBeInTheDocument();
});
