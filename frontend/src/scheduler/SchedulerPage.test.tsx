import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { SchedulerPage } from './SchedulerPage';

const item = {
  type: 'PERSONAL_TODO', id: 'todo-1', title: '운영체제 과제',
  startsAt: '2026-08-11T15:00:00Z', originalStartsAt: '2026-08-11T15:00:00Z',
  endsAt: '2026-08-12T15:00:00Z', allDay: true, completed: false, completedAt: null,
  color: '#2563EB', courseId: null, courseName: '운영체제', important: false,
  folderId: null, folderName: null, displayOrder: 0, displayOrderByDate: {},
  scheduledDate: '2026-08-12', inLibrary: false, userModified: false,
  plannedStartAt: null, plannedEndAt: null,
};

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date('2026-08-11T03:00:00Z'));
});

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it('shows the whole week, groups unassigned Todos and persists a one-hour drop', async () => {
  const requests: Request[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init); requests.push(request);
    if (new URL(request.url).pathname === '/api/auth/csrf') return new Response(null, { status: 204 });
    if (request.method === 'PATCH') return json({
      ...item, scheduledDate: '2026-08-12',
      plannedStartAt: '2026-08-12T01:00:00.000Z', plannedEndAt: '2026-08-12T02:00:00.000Z',
    });
    return json([item]);
  }));

  render(<SchedulerPage />);
  expect(await screen.findByText('운영체제 과제')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'Weekly Scheduler' })).toBeInTheDocument();
  expect(screen.getByText('배치한 Todo를 바탕으로 한 주의 흐름을 계획해 보세요. '
    + '요일과 시간을 옮기면 캘린더와 Todo에도 함께 반영돼요.')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '미배치 Todo' })).toBeInTheDocument();
  const scopeHelp = screen.getByRole('button', { name: '미배치 Todo 표시 범위 안내' });
  expect(scopeHelp).toHaveAttribute('aria-describedby', 'scheduler-unplanned-scope-tooltip');
  expect(screen.getByRole('tooltip')).toHaveTextContent('현재 보고 있는 주의 미배치 Todo만 표시됩니다.');
  expect(screen.getByLabelText('2026-08-12 시간 배치')).toBeInTheDocument();
  expect(screen.getByText('D-1')).toBeInTheDocument();

  const transfer = dataTransfer();
  fireEvent.dragStart(screen.getByText('운영체제 과제').closest('[draggable="true"]')!, { dataTransfer: transfer });
  const lane = screen.getByLabelText('2026-08-12 시간 배치');
  vi.spyOn(lane, 'getBoundingClientRect').mockReturnValue({
    top: 0, left: 0, right: 100, bottom: 1176, width: 100, height: 1176, x: 0, y: 0, toJSON: () => ({}),
  });
  fireEvent.dragOver(lane, { dataTransfer: transfer, clientY: 168 });
  expect(screen.getByLabelText('배치 미리보기')).toBeInTheDocument();
  fireEvent.drop(lane, { dataTransfer: transfer, clientY: 168 });

  await waitFor(() => expect(requests.some((request) => request.method === 'PATCH')).toBe(true));
  const patch = requests.find((request) => request.method === 'PATCH')!;
  expect(new URL(patch.url).pathname).toBe('/api/calendar-items/PERSONAL_TODO/todo-1/schedule');
  await expect(patch.clone().json()).resolves.toEqual({
    plannedStartAt: '2026-08-11T23:00:00.000Z', plannedEndAt: '2026-08-12T00:00:00.000Z',
  });
});

it('collapses the unassigned Todo panel and uses week-neutral empty copy', async () => {
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const request = new Request(input);
    if (new URL(request.url).pathname === '/api/auth/csrf') return new Response(null, { status: 204 });
    return json([]);
  }));

  render(<SchedulerPage />);
  expect(await screen.findByText('이 주의 Todo를 모두 배치했어요.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '미배치 Todo 패널 닫기' }));
  expect(screen.queryByRole('heading', { name: '미배치 Todo' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '미배치 Todo 패널 열기' })).toBeInTheDocument();
});

function json(body: unknown) {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
}

function dataTransfer() {
  const values = new Map<string, string>();
  const transfer = {
    effectAllowed: 'all', dropEffect: 'none', files: [], items: [], types: [] as string[],
    setData(type: string, value: string) { values.set(type, value); transfer.types = [...values.keys()]; },
    getData(type: string) { return values.get(type) ?? ''; }, clearData() { values.clear(); }, setDragImage() {},
  };
  return transfer as unknown as DataTransfer;
}
