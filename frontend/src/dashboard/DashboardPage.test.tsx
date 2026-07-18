import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { CalendarItem, Course } from '../api/calendar';
import { DashboardPage } from './DashboardPage';

let items: CalendarItem[];
let courses: Course[];
let failCompletion = false;
let expireTodoSession = false;
const requests: Request[] = [];

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date('2026-07-14T03:00:00Z'));
  document.cookie = 'XSRF-TOKEN=csrf-token; Path=/';
  sessionStorage.clear();
  failCompletion = false;
  expireTodoSession = false;
  requests.length = 0;
  courses = [
    { id: 'course-ds', name: '자료구조', color: '#2563EB' },
    { id: 'course-os', name: '운영체제', color: '#16A34A' },
  ];
  items = [
    imported('event-ds', '3주차 퀴즈 제출', '2026-07-14T01:00:00Z', courses[0]),
    imported('event-os', '운영체제 강의', '2026-07-14T03:00:00Z', courses[1]),
    imported('event-1', '보강 공지', '2026-07-15T01:00:00Z', courses[0]),
    imported('event-2', '과제 안내', '2026-07-15T02:00:00Z', courses[0]),
    imported('event-3', '팀 발표', '2026-07-15T03:00:00Z', courses[1]),
    imported('event-4', '시험 범위', '2026-07-15T04:00:00Z', courses[1]),
  ];
  vi.stubGlobal('fetch', vi.fn(handleFetch));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('filters courses and completes an imported item', async () => {
  render(<DashboardPage />);
  expect(await screen.findByText('3주차 퀴즈 제출')).toBeInTheDocument();

  fireEvent.click(screen.getByLabelText('자료구조 강좌 숨기기'));
  expect(screen.queryByText('3주차 퀴즈 제출')).not.toBeInTheDocument();
  fireEvent.click(screen.getByLabelText('운영체제 강의 완료'));

  expect(await screen.findByText('1 / 1 완료')).toBeInTheDocument();
});

it('collapses the left and right panels independently and keeps their open controls available', async () => {
  render(<DashboardPage />);
  expect(await screen.findByRole('heading', { name: '세린더' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '7월 14일 일정' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '왼쪽 패널 닫기' }));
  expect(screen.queryByRole('heading', { name: '세린더' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '왼쪽 패널 열기' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '7월 14일 일정' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '오른쪽 패널 닫기' }));
  expect(screen.queryByRole('heading', { name: '7월 14일 일정' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '오른쪽 패널 열기' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '왼쪽 패널 열기' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '왼쪽 패널 열기' }));
  expect(screen.getByRole('heading', { name: '세린더' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '오른쪽 패널 열기' })).toBeInTheDocument();
});

it('hides both panels in weekly focus and restores the saved monthly panel state', async () => {
  render(<DashboardPage />);
  await screen.findByRole('heading', { name: '세린더' });
  fireEvent.click(screen.getByRole('button', { name: '왼쪽 패널 닫기' }));
  fireEvent.click(screen.getByRole('button', { name: '주간 확대' }));

  expect(screen.queryByRole('heading', { name: '세린더' })).not.toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: '7월 14일 일정' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '왼쪽 패널 열기' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '오른쪽 패널 열기' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '월간 보기' }));
  expect(screen.queryByRole('heading', { name: '세린더' })).not.toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '7월 14일 일정' })).toBeInTheDocument();
});

it('shows only incomplete items in the remaining view', async () => {
  items = items.map((item) => item.id === 'event-ds' ? { ...item, completed: true } : item);
  render(<DashboardPage />);
  await screen.findByText('3주차 퀴즈 제출');

  fireEvent.click(screen.getByRole('button', { name: '남은 일정' }));

  expect(screen.queryByText('3주차 퀴즈 제출')).not.toBeInTheDocument();
  expect(screen.getByText('운영체제 강의')).toBeInTheDocument();
});

it('navigates months, returns to today, selects a date, and summarizes overflow', async () => {
  items = Array.from({ length: 4 }, (_, index) =>
    personal(`todo-${index}`, `할 일 ${index + 1}`, `2026-07-15T0${index + 1}:00:00Z`));
  render(<DashboardPage />);
  expect(await screen.findByRole('heading', { name: '2026년 7월' })).toBeInTheDocument();
  expect(screen.getByText('외 1개')).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '다음 달' }));
  expect(await screen.findByRole('heading', { name: '2026년 8월' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '오늘' }));
  expect(await screen.findByRole('heading', { name: '2026년 7월' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 15일 선택' }));
  expect(screen.getByRole('heading', { name: '7월 15일 일정' })).toBeInTheDocument();
});

it('shows a multi-day all-day item on every Seoul date it spans', async () => {
  items = [{
    ...imported('event-retreat', '여름 집중 세미나', '2026-07-13T15:00:00Z', courses[0]),
    endsAt: '2026-07-16T15:00:00Z', allDay: true,
  }];

  render(<DashboardPage />);
  expect(await screen.findAllByText('여름 집중 세미나')).toHaveLength(3);

  ['14', '15', '16'].forEach((day) => {
    const dateCell = screen.getByRole('button', { name: `2026년 7월 ${day}일 선택` }).parentElement!;
    expect(within(dateCell).getByText('여름 집중 세미나')).toBeInTheDocument();
  });
  const endDateCell = screen.getByRole('button', { name: '2026년 7월 17일 선택' }).parentElement!;
  expect(within(endDateCell).queryByText('여름 집중 세미나')).not.toBeInTheDocument();
});

it('opens a seven-day weekly calendar and navigates weeks', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));

  const week = screen.getByRole('region', { name: '주간 달력' });
  expect(within(week).getAllByRole('button', { name: /2026년 7월 \d+일 선택/ })).toHaveLength(7);
  expect(within(week).getByRole('button', { name: '이전 주' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '다음 주' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '이번 주' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '보강 공지' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '과제 안내' })).toBeInTheDocument();
  expect(within(week).queryByRole('button', { name: '자료구조 · 2개' })).not.toBeInTheDocument();

  fireEvent.click(within(week).getByRole('button', { name: '이전 주' }));
  expect(screen.getByRole('button', { name: '2026년 7월 5일 선택' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '다음 주' }));
  fireEvent.click(within(week).getByRole('button', { name: '다음 주' }));
  expect(screen.getByRole('button', { name: '2026년 7월 19일 선택' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '이번 주' }));
  expect(screen.getByRole('button', { name: '2026년 7월 12일 선택' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '월간 보기' }));
  expect(screen.getByRole('region', { name: '월간 달력' })).toBeInTheDocument();
});

it('requests weekly items from Seoul midnight boundaries', async () => {
  vi.setSystemTime(new Date('2026-07-11T16:00:00Z'));
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));

  await waitFor(() => {
    const request = requests.filter((candidate) => new URL(candidate.url).pathname === '/api/calendar-items').at(-1)!;
    const query = new URL(request.url).searchParams;
    expect(query.get('from')).toBe('2026-07-11T15:00:00.000Z');
    expect(query.get('to')).toBe('2026-07-18T15:00:00.000Z');
  });
  expect(screen.getByRole('button', { name: '2026년 7월 12일 선택' })).toBeInTheDocument();
});

it('summarizes same-course imports in month and keeps personal todos individual', async () => {
  items = [
    imported('event-ds-1', '퀴즈', '2026-07-15T01:00:00Z', courses[0]),
    { ...imported('event-ds-2', '과제', '2026-07-15T02:00:00Z', courses[0]), completed: true },
    personal('todo-1', '책 반납', '2026-07-15T03:00:00Z'),
  ];

  render(<DashboardPage />);
  const dateCell = (await screen.findByRole('button', { name: '2026년 7월 15일 선택' })).parentElement!;
  expect(within(dateCell).getAllByRole('button', { name: '자료구조 · 2개, 미완료 포함' })).toHaveLength(1);
  expect(within(dateCell).getByRole('button', { name: '자료구조 · 2개, 미완료 포함' })).not.toHaveClass('completed');
  expect(within(dateCell).getByRole('button', { name: '책 반납' })).toBeInTheDocument();
});

it('marks a monthly course summary complete only when every event is complete', async () => {
  items = [
    { ...imported('event-ds-1', '퀴즈', '2026-07-15T01:00:00Z', courses[0]), completed: true },
    { ...imported('event-ds-2', '과제', '2026-07-15T02:00:00Z', courses[0]), completed: true },
  ];

  render(<DashboardPage />);
  const dateCell = (await screen.findByRole('button', { name: '2026년 7월 15일 선택' })).parentElement!;
  expect(within(dateCell).getByRole('button', { name: '자료구조 · 2개, 전체 완료' })).toHaveClass('completed');
});

it('shows range items individually in week and selecting a spanned date fills its list', async () => {
  items = [{
    ...imported('event-retreat', '여름 집중 세미나', '2026-07-13T15:00:00Z', courses[0]),
    endsAt: '2026-07-16T15:00:00Z', allDay: true,
  }];

  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));
  const week = screen.getByRole('region', { name: '주간 달력' });
  expect(within(week).getAllByRole('button', { name: '여름 집중 세미나' })).toHaveLength(3);

  const dateColumn = within(week).getByRole('button', { name: '2026년 7월 16일 선택' }).closest('article')!;
  fireEvent.click(within(dateColumn).getByRole('button', { name: '여름 집중 세미나' }));
  fireEvent.click(screen.getByRole('button', { name: '닫기' }));
  expect(screen.getByRole('heading', { name: '7월 16일 일정' })).toBeInTheDocument();
  expect(screen.getByText('여름 집중 세미나 · 자료구조')).toBeInTheDocument();
});

it('updates a course color', async () => {
  render(<DashboardPage />);
  const color = await screen.findByLabelText('자료구조 강좌 색상');
  fireEvent.change(color, { target: { value: '#AA3377' } });

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/courses/course-ds' && request.method === 'PATCH')).toBe(true));
  expect((color as HTMLInputElement).value).toBe('#aa3377');
});

it('refetches courses after import and makes a newly imported course visible', async () => {
  const { rerender } = render(<DashboardPage revision={0} />);
  await screen.findByText('3주차 퀴즈 제출');
  const newCourse = { id: 'course-new', name: '컴퓨터구조', color: '#AA3377' };
  courses = [...courses, newCourse];
  items = [...items, imported('event-new', '파이프라인 과제', '2026-07-14T06:00:00Z', newCourse)];

  rerender(<DashboardPage revision={1} />);

  expect(await screen.findByLabelText('컴퓨터구조 강좌 숨기기')).toBeInTheDocument();
  expect(await screen.findByText('파이프라인 과제')).toBeInTheDocument();
});

it('keeps imported source fields read-only and saves a note', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByText('3주차 퀴즈 제출'));

  expect(screen.getByLabelText('일정 제목')).toBeDisabled();
  expect(screen.getByLabelText('일정 날짜')).toBeDisabled();
  fireEvent.change(screen.getByLabelText('메모'), { target: { value: '복습하기' } });
  fireEvent.click(screen.getByRole('button', { name: '메모 저장' }));

  await waitFor(() => expect(items.find((item) => item.id === 'event-ds')?.note).toBe('복습하기'));
});

it('preserves an imported note when completing and completion when saving a note', async () => {
  items = items.map((item) => item.id === 'event-os' ? { ...item, note: '기존 메모' } : item);
  render(<DashboardPage />);
  await screen.findByText('운영체제 강의');
  fireEvent.click(screen.getByLabelText('운영체제 강의 완료'));
  await waitFor(() => expect(items.find((item) => item.id === 'event-os')).toMatchObject({
    completed: true, note: '기존 메모',
  }));

  fireEvent.click(screen.getByText('운영체제 강의'));
  fireEvent.change(screen.getByLabelText('메모'), { target: { value: '새 메모' } });
  fireEvent.click(screen.getByRole('button', { name: '메모 저장' }));

  await waitFor(() => expect(items.find((item) => item.id === 'event-os')).toMatchObject({
    completed: true, note: '새 메모',
  }));
});

it('creates, edits, and deletes a personal todo', async () => {
  render(<DashboardPage />);
  await screen.findByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '새 할 일' }));
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '책 반납' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));
  expect(await screen.findByText('책 반납')).toBeInTheDocument();

  fireEvent.click(screen.getByText('책 반납'));
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '도서관 책 반납' } });
  fireEvent.click(screen.getByRole('button', { name: '변경 저장' }));
  expect(await screen.findByText('도서관 책 반납')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '할 일 삭제' }));
  fireEvent.click(screen.getByRole('button', { name: '삭제 확인' }));
  await waitFor(() => expect(screen.queryByText('도서관 책 반납')).not.toBeInTheDocument());
});

it('rolls an optimistic completion back when the API fails', async () => {
  failCompletion = true;
  render(<DashboardPage />);
  await screen.findByText('운영체제 강의');
  const checkbox = screen.getByLabelText('운영체제 강의 완료');
  fireEvent.click(checkbox);

  expect(await screen.findByRole('alert')).toHaveTextContent('완료 상태를 저장하지 못했습니다.');
  expect(checkbox).not.toBeChecked();
  expect(screen.getByText('0 / 2 완료')).toBeInTheDocument();
});

it('shows an empty date and preserves a todo draft after session expiry', async () => {
  render(<DashboardPage />);
  await screen.findByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 16일 선택' }));
  expect(screen.getByText('이 날짜에는 일정이 없습니다.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '새 할 일' }));
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '로그인 뒤 이어쓰기' } });
  fireEvent.change(screen.getByLabelText('메모'), { target: { value: '임시 메모' } });
  expireTodoSession = true;
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('로그인 후 다시 시도');
  expect(JSON.parse(sessionStorage.getItem('serinder.todo-draft') ?? '{}')).toMatchObject({
    title: '로그인 뒤 이어쓰기', note: '임시 메모',
  });
});

async function handleFetch(input: RequestInfo | URL, init?: RequestInit) {
  const request = new Request(input, init);
  requests.push(request);
  const { pathname } = new URL(request.url);
  if (pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
  if (pathname === '/api/courses' && request.method === 'GET') return json(courses);
  if (pathname === '/api/calendar-items') return json(items);
  if (pathname.startsWith('/api/courses/') && request.method === 'PATCH') {
    const id = pathname.split('/').at(-1)!;
    const patch = await request.json() as { color: string };
    courses = courses.map((course) => course.id === id ? { ...course, color: patch.color } : course);
    return json(courses.find((course) => course.id === id));
  }
  if (pathname.startsWith('/api/events/') && request.method === 'PATCH') {
    const id = pathname.split('/')[3];
    const patch = await request.json() as Partial<CalendarItem>;
    if (failCompletion && 'completed' in patch) return jsonError(500);
    items = items.map((item) => item.id === id ? { ...item, ...patch } : item);
    return json(items.find((item) => item.id === id));
  }
  if (pathname === '/api/todos' && request.method === 'POST') {
    if (expireTodoSession) return json({ code: 'UNAUTHORIZED', message: 'expired', fieldErrors: {}, traceId: 'trace-auth' }, 401);
    const body = await request.json() as { title: string; note: string; dueAt: string; allDay: boolean };
    const created: CalendarItem = {
      type: 'PERSONAL_TODO', id: 'todo-new', title: body.title, note: body.note,
      startsAt: `${body.dueAt}T00:00:00Z`, endsAt: null, allDay: body.allDay,
      completed: false, completedAt: null, color: '#7B2336', courseId: null, courseName: null,
    };
    items = [...items, created];
    return json(created, 201);
  }
  if (pathname.startsWith('/api/todos/') && request.method === 'PATCH') {
    const id = pathname.split('/').at(-1)!;
    const patch = await request.json() as Partial<CalendarItem>;
    items = items.map((item) => item.id === id ? { ...item, ...patch } : item);
    return json(items.find((item) => item.id === id));
  }
  if (pathname.startsWith('/api/todos/') && request.method === 'DELETE') {
    const id = pathname.split('/').at(-1)!;
    items = items.filter((item) => item.id !== id);
    return new Response(null, { status: 204 });
  }
  throw new Error(`Unhandled ${request.method} ${pathname}`);
}

function imported(id: string, title: string, startsAt: string, course: Course): CalendarItem {
  return { type: 'IMPORTED_EVENT', id, title, startsAt, endsAt: null, allDay: false,
    completed: false, completedAt: null, note: null, color: course.color,
    courseId: course.id, courseName: course.name };
}

function personal(id: string, title: string, startsAt: string): CalendarItem {
  return { type: 'PERSONAL_TODO', id, title, startsAt, endsAt: null, allDay: false,
    completed: false, completedAt: null, note: null, color: '#7B2336',
    courseId: null, courseName: null };
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function jsonError(status: number) {
  return json({ code: 'REQUEST_FAILED', message: 'failed', fieldErrors: {}, traceId: 'trace-dashboard' }, status);
}
