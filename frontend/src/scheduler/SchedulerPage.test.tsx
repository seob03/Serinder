import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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
  localStorage.removeItem('serinder.dashboard-sidebar-width');
});

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it('shows the whole week, groups unassigned Todos and persists a one-hour drop', async () => {
  const requests: Request[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init); requests.push(request);
    if (new URL(request.url).pathname === '/api/auth/csrf') return new Response(null, { status: 204 });
    if (new URL(request.url).pathname === '/api/calendar-items/library') return json([]);
    if (new URL(request.url).pathname === '/api/todo-folders') return json([]);
    if (request.method === 'PATCH') return json({
      ...item, scheduledDate: '2026-08-12',
      plannedStartAt: '2026-08-12T01:00:00.000Z', plannedEndAt: '2026-08-12T02:00:00.000Z',
    });
    return json([item]);
  }));

  render(<SchedulerPage mode="placement" onModeChange={vi.fn()} />);
  expect(await screen.findByText('운영체제 과제')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'Todo 시간표' })).toBeInTheDocument();
  const timetableHelp = screen.getByRole('button', { name: 'Todo 시간표 안내' });
  expect(timetableHelp).toHaveAttribute('aria-describedby', 'scheduler-intro-tooltip');
  expect(screen.getByRole('tooltip', { name: 'Todo 시간표 안내 내용' }))
    .toHaveTextContent('작성한 Todo를 바탕으로 한 주의 시간표를 만들 수 있어요. '
      + 'Todo를 잡고 직접 시간표에 옮겨보세요!');
  expect(screen.getByRole('heading', { name: '미배치 Todo' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '시간 배치' })).toHaveAttribute('aria-pressed', 'true');
  const scopeHelp = screen.getByRole('button', { name: '미배치 Todo 표시 범위 안내' });
  expect(scopeHelp).toHaveAttribute('aria-describedby', 'scheduler-unplanned-scope-tooltip');
  expect(screen.getByRole('tooltip', { name: '미배치 Todo 안내 내용' }))
    .toHaveTextContent('현재 보고 있는 주의 미배치 Todo만 표시됩니다. '
      + '요일과 시간을 옮기면 캘린더와 Todo에도 함께 반영돼요.');
  expect(screen.getByLabelText('2026-08-12 시간 배치')).toBeInTheDocument();
  expect(screen.getByText('D-1')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '이번 주' }))
    .toHaveTextContent('2026년 8월 9일 – 15일');
  expect(document.querySelector('.scheduler-week-header')).toHaveClass('week-board-toolbar');
  expect(screen.queryByRole('heading', { name: '보관함' })).not.toBeInTheDocument();
  expect(requests.some((request) => new URL(request.url).pathname === '/api/calendar-items/library')).toBe(false);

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

it('uses only the unplanned Todo card as its native drag preview', async () => {
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const request = new Request(input);
    if (new URL(request.url).pathname === '/api/auth/csrf') return new Response(null, { status: 204 });
    return json([item]);
  }));

  render(<SchedulerPage mode="placement" onModeChange={vi.fn()} weekStart="2026-08-09" />);
  const card = (await screen.findByText('운영체제 과제')).closest('[draggable="true"]')!;
  const transfer = dataTransfer();
  const setDragImage = vi.spyOn(transfer, 'setDragImage');
  fireEvent.dragStart(card, { dataTransfer: transfer });

  expect(setDragImage).toHaveBeenCalledTimes(1);
  expect((setDragImage.mock.calls[0][0] as HTMLElement)).toHaveClass(
    'scheduler-unplanned-card', 'todo-drag-preview-card');
});

it('opens an unplanned Todo editor and moves a changed date back to the unplanned list', async () => {
  const requests: Request[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init); requests.push(request);
    const path = new URL(request.url).pathname;
    if (path === '/api/auth/csrf') return new Response(null, { status: 204 });
    if (path === '/api/courses') return json([{ id: 'course-1', name: '운영체제', color: '#2563EB' }]);
    if (path === '/api/todo-colors') return json([
      { id: 'color-1', label: '운영체제', color: '#2563EB', displayOrder: 0 },
    ]);
    if (path === '/api/todos/todo-1' && request.method === 'PATCH') {
      return json({ ...item, title: '운영체제 복습', scheduledDate: '2026-08-12' });
    }
    if (path.endsWith('/schedule') && request.method === 'PATCH') {
      return json({ ...item, title: '운영체제 복습', plannedStartAt: null, plannedEndAt: null });
    }
    if (path.endsWith('/placement') && request.method === 'PATCH') {
      return json({ ...item, title: '운영체제 복습', scheduledDate: '2026-08-14',
        plannedStartAt: null, plannedEndAt: null });
    }
    return json([item]);
  }));

  render(<SchedulerPage mode="placement" onModeChange={vi.fn()} weekStart="2026-08-09" />);
  fireEvent.click(await screen.findByRole('button', { name: '운영체제 과제 상세보기' }));

  expect(screen.getByRole('dialog', { name: '시간표 할 일 상세보기' })).toBeInTheDocument();
  expect(within(screen.getByRole('dialog', { name: '시간표 할 일 상세보기' }))
    .getByText('8월 12일 수요일')).toBeInTheDocument();
  fireEvent.click(await screen.findByRole('button', { name: '운영체제 색상 선택 열기' }));
  expect(screen.getByRole('option', { name: '운영체제 색상 선택' })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '운영체제 복습' } });
  fireEvent.change(screen.getByLabelText('이동할 날짜'), { target: { value: '2026-08-14' } });
  fireEvent.click(screen.getByRole('button', { name: '저장' }));

  await waitFor(() => expect(requests.filter((request) => request.method === 'PATCH')).toHaveLength(2));
  const patches = requests.filter((request) => request.method === 'PATCH');
  expect(patches.map((request) => new URL(request.url).pathname)).toEqual([
    '/api/todos/todo-1',
    '/api/calendar-items/PERSONAL_TODO/todo-1/placement',
  ]);
  await expect(patches[1].clone().json()).resolves.toEqual({
    scheduledDate: '2026-08-14', folderId: null, displayOrder: 0,
  });
  await waitFor(() => expect(screen.queryByRole('dialog', { name: '시간표 할 일 상세보기' }))
    .not.toBeInTheDocument());
});

it('opens the same detail editor from a Todo already placed on the timetable', async () => {
  const requests: Request[] = [];
  const planned = {
    ...item,
    plannedStartAt: '2026-08-12T01:00:00Z', plannedEndAt: '2026-08-12T02:00:00Z',
  };
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init); requests.push(request);
    const path = new URL(request.url).pathname;
    if (path === '/api/auth/csrf') return new Response(null, { status: 204 });
    if (path === '/api/courses' || path === '/api/todo-colors') return json([]);
    if (path === '/api/todos/todo-1' && request.method === 'PATCH') return json(planned);
    if (path.endsWith('/schedule') && request.method === 'PATCH') {
      return json({ ...planned, plannedStartAt: null, plannedEndAt: null });
    }
    if (path.endsWith('/placement') && request.method === 'PATCH') {
      return json({ ...planned, scheduledDate: '2026-08-13', plannedStartAt: null, plannedEndAt: null });
    }
    return json([planned]);
  }));

  render(<SchedulerPage mode="placement" onModeChange={vi.fn()} weekStart="2026-08-09" />);
  fireEvent.click(await screen.findByRole('button', { name: '운영체제 과제 상세보기' }));

  expect(screen.getByRole('dialog', { name: '시간표 할 일 상세보기' })).toBeInTheDocument();
  expect(screen.getByText('8월 12일 수요일')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('이동할 날짜'), { target: { value: '2026-08-13' } });
  fireEvent.click(screen.getByRole('button', { name: '저장' }));

  await waitFor(() => expect(requests.filter((request) => request.method === 'PATCH')).toHaveLength(3));
  const patches = requests.filter((request) => request.method === 'PATCH');
  expect(patches.map((request) => new URL(request.url).pathname)).toEqual([
    '/api/todos/todo-1',
    '/api/calendar-items/PERSONAL_TODO/todo-1/schedule',
    '/api/calendar-items/PERSONAL_TODO/todo-1/placement',
  ]);
  await expect(patches[1].clone().json()).resolves.toEqual({ plannedStartAt: null, plannedEndAt: null });
});

it('does not open the Todo editor after resizing a timetable block', async () => {
  const planned = {
    ...item,
    plannedStartAt: '2026-08-12T01:00:00Z', plannedEndAt: '2026-08-12T03:00:00Z',
  };
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const request = new Request(input);
    if (new URL(request.url).pathname === '/api/auth/csrf') return new Response(null, { status: 204 });
    return json([planned]);
  }));

  render(<SchedulerPage mode="placement" onModeChange={vi.fn()} weekStart="2026-08-09" />);
  const block = await screen.findByRole('button', { name: '운영체제 과제 상세보기' });
  const resizeHandle = screen.getByRole('button', { name: '운영체제 과제 길이 조절' });

  fireEvent.pointerDown(resizeHandle, { clientY: 100 });
  fireEvent.pointerMove(window, { clientY: 46 });
  fireEvent.click(block);

  expect(screen.queryByRole('dialog', { name: '시간표 할 일 상세보기' })).not.toBeInTheDocument();
  fireEvent.pointerCancel(window);
  fireEvent.click(block);
  expect(screen.getByRole('dialog', { name: '시간표 할 일 상세보기' })).toBeInTheDocument();
});

it('collapses the unassigned Todo panel and uses week-neutral empty copy', async () => {
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const request = new Request(input);
    if (new URL(request.url).pathname === '/api/auth/csrf') return new Response(null, { status: 204 });
    if (new URL(request.url).pathname === '/api/calendar-items/library') return json([]);
    if (new URL(request.url).pathname === '/api/todo-folders') return json([]);
    return json([]);
  }));

  render(<SchedulerPage mode="placement" onModeChange={vi.fn()} />);
  expect(await screen.findByText('이 주의 Todo를 모두 배치했어요.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '미배치 Todo 패널 닫기' }));
  expect(screen.queryByRole('heading', { name: '미배치 Todo' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '미배치 Todo 패널 열기' })).toBeInTheDocument();
  expect(screen.queryByText('미배치')).not.toBeInTheDocument();
});

it('keeps week navigation click-only while a Todo is being dragged', async () => {
  const onWeekStartChange = vi.fn();
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const request = new Request(input);
    if (new URL(request.url).pathname === '/api/auth/csrf') return new Response(null, { status: 204 });
    return json([item]);
  }));

  render(<SchedulerPage mode="placement" onModeChange={vi.fn()}
    weekStart="2026-08-09" onWeekStartChange={onWeekStartChange} />);
  const transfer = dataTransfer();
  fireEvent.dragStart(await screen.findByText('운영체제 과제'), { dataTransfer: transfer });
  const nextWeek = screen.getByRole('button', { name: '다음 주' });
  fireEvent.dragEnter(nextWeek, { dataTransfer: transfer });
  await vi.advanceTimersByTimeAsync(700);

  expect(onWeekStartChange).not.toHaveBeenCalled();
  fireEvent.click(nextWeek);
  expect(onWeekStartChange).toHaveBeenCalledWith('2026-08-16');
});

it('uses the shared sidebar width and resets a resized placement sidebar on double click', async () => {
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const request = new Request(input);
    if (new URL(request.url).pathname === '/api/auth/csrf') return new Response(null, { status: 204 });
    return json([]);
  }));

  render(<SchedulerPage mode="placement" onModeChange={vi.fn()} />);
  await screen.findByText('이 주의 Todo를 모두 배치했어요.');
  const scheduler = document.querySelector<HTMLElement>('.weekly-scheduler')!;
  const handle = screen.getByRole('separator', { name: '시간 배치 사이드바 너비 조절' });

  expect(scheduler.style.getPropertyValue('--scheduler-sidebar-width')).toBe('256px');
  fireEvent(handle, pointerAt('pointerdown', 256));
  fireEvent(window, pointerAt('pointermove', 284));
  fireEvent(window, pointerAt('pointerup', 284));
  expect(scheduler.style.getPropertyValue('--scheduler-sidebar-width')).toBe('284px');
  expect(localStorage.getItem('serinder.dashboard-sidebar-width')).toBe('284');

  fireEvent.doubleClick(handle);
  expect(scheduler.style.getPropertyValue('--scheduler-sidebar-width')).toBe('256px');
  expect(localStorage.getItem('serinder.dashboard-sidebar-width')).toBe('256');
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

function pointerAt(type: string, clientX: number) {
  const event = new Event(type, { bubbles: true });
  Object.defineProperty(event, 'clientX', { value: clientX });
  return event;
}
