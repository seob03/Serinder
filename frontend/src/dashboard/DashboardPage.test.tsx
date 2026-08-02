import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { CalendarItem, Course, TodoColor, TodoFolder } from '../api/calendar';
import { DashboardPage } from './DashboardPage';

let items: CalendarItem[];
let todoLibrary: CalendarItem[];
let courses: Course[];
let folders: TodoFolder[];
let palette: TodoColor[];
let subscription: Record<string, unknown>;
let failCompletion = false;
let expireTodoSession = false;
let resetPositionOnCompletion = false;
let deferPaletteReorderResponses = false;
let deferredPaletteReorders: Array<{ ids: string[]; resolve(): void }>;
let deferPaletteDeleteFailure = false;
let resolvePaletteDeleteFailure: (() => void) | null;
const requests: Request[] = [];

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date('2026-07-14T03:00:00Z'));
  document.cookie = 'XSRF-TOKEN=csrf-token; Path=/';
  sessionStorage.clear();
  failCompletion = false;
  expireTodoSession = false;
  resetPositionOnCompletion = false;
  deferPaletteReorderResponses = false;
  deferredPaletteReorders = [];
  deferPaletteDeleteFailure = false;
  resolvePaletteDeleteFailure = null;
  requests.length = 0;
  courses = [
    { id: 'course-ds', name: '자료구조', color: '#2563EB' },
    { id: 'course-os', name: '운영체제', color: '#16A34A' },
  ];
  folders = [{ id: 'folder-study', name: '학업', collapsed: false, displayOrder: 0 }];
  palette = [
    { id: 'pink', color: '#DB2777', builtIn: true, displayOrder: 0 },
    { id: 'yellow', color: '#CA8A04', builtIn: true, displayOrder: 1 },
    { id: 'green', color: '#16A34A', builtIn: true, displayOrder: 2 },
    { id: 'blue', color: '#2563EB', builtIn: true, displayOrder: 3 },
  ];
  subscription = { configured: false };
  items = [
    imported('event-ds', '3주차 퀴즈 제출', '2026-07-14T01:00:00Z', courses[0]),
    imported('event-os', '운영체제 강의', '2026-07-14T03:00:00Z', courses[1]),
    imported('event-1', '보강 공지', '2026-07-15T01:00:00Z', courses[0]),
    imported('event-2', '과제 안내', '2026-07-15T02:00:00Z', courses[0]),
    imported('event-3', '팀 발표', '2026-07-15T03:00:00Z', courses[1]),
    imported('event-4', '시험 범위', '2026-07-15T04:00:00Z', courses[1]),
  ];
  todoLibrary = [];
  vi.stubGlobal('fetch', vi.fn(handleFetch));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('keeps courses out of the sidebar and completes an imported item', async () => {
  render(<DashboardPage />);
  expect((await screen.findAllByText('3주차 퀴즈 제출')).length).toBeGreaterThan(0);

  expect(screen.queryByRole('heading', { name: '강좌' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByLabelText('운영체제 강의 완료'));

  expect(await screen.findByText('1 / 2 완료')).toBeInTheDocument();
});

it('collapses only the left panel and keeps the selected-day panel visible', async () => {
  render(<DashboardPage />);
  expect(await screen.findByRole('heading', { name: '세린더' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '7월 14일 일정' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '왼쪽 패널 닫기' }));
  expect(screen.queryByRole('heading', { name: '세린더' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '왼쪽 패널 열기' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '7월 14일 일정' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /오른쪽 패널/ })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '왼쪽 패널 열기' }));
  expect(screen.getByRole('heading', { name: '세린더' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '7월 14일 일정' })).toBeInTheDocument();
});

it('keeps the calendar rendered without a loading message while changing ranges', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');

  fireEvent.click(screen.getByRole('button', { name: '다음 달' }));
  expect(screen.getByRole('region', { name: '월간 달력' })).toBeInTheDocument();
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '주간 확대' }));
  expect(screen.getByRole('region', { name: '주간 달력' })).toBeInTheDocument();
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
});

it('does not restore stale prefetched state after completing an item and returning to the month', async () => {
  render(<DashboardPage />);
  const completion = await screen.findByRole('checkbox', { name: '운영체제 강의 완료' });

  fireEvent.click(completion);
  await waitFor(() => expect(completion).toBeChecked());

  fireEvent.click(screen.getByRole('button', { name: '다음 달' }));
  fireEvent.click(screen.getByRole('button', { name: '이전 달' }));

  expect(screen.getByRole('checkbox', { name: '운영체제 강의 완료' })).toBeChecked();
});

it('keeps separate monthly and weekly sidebar states and shows profile only with the sidebar', async () => {
  render(<DashboardPage userEmail="student@sejong.ac.kr" onLogout={vi.fn()} />);
  await screen.findByRole('heading', { name: '세린더' });
  expect(screen.getByRole('button', { name: '내정보 열기' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '왼쪽 패널 닫기' }));
  fireEvent.click(screen.getByRole('button', { name: '주간 확대' }));

  expect(screen.queryByRole('heading', { name: '세린더' })).not.toBeInTheDocument();
  expect(screen.queryByLabelText('선택 날짜 패널')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '왼쪽 패널 열기' })).toHaveClass('panel-bookmark');
  expect(screen.queryByRole('button', { name: '내정보 열기' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /오른쪽 패널/ })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '왼쪽 패널 열기' }));
  expect(screen.getByRole('heading', { name: '세린더' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '내정보 열기' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '월간 보기' }));
  expect(screen.queryByRole('heading', { name: '세린더' })).not.toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '7월 14일 일정' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '내정보 열기' })).not.toBeInTheDocument();
});

it('uses the full weekly board for seven checkable day columns with compact add actions', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));

  const week = screen.getByRole('region', { name: '주간 달력' });
  expect(within(week).getAllByRole('region', { name: /2026년 7월 \d+일 할 일/ })).toHaveLength(7);
  expect(within(week).getByRole('checkbox', { name: '3주차 퀴즈 제출 완료' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '2026년 7월 14일 새 할 일' })).toHaveClass('week-add-todo');
});

it('opens a centered editor for the date-specific weekly add action', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 16일 새 할 일' }));

  const dialog = screen.getByRole('dialog', { name: '주간 새 할 일' });
  expect(within(dialog).getByRole('heading', { name: '새 할 일' })).toBeInTheDocument();
  expect(within(dialog).getByLabelText('할 일 날짜')).toHaveValue('2026-07-16');
});

it('completes an imported event directly in weekly focus', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));
  fireEvent.click(screen.getByRole('checkbox', { name: '3주차 퀴즈 제출 완료' }));

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/events/event-ds/state' && request.method === 'PATCH')).toBe(true));
});

it('returns focus to the date add action after deleting a weekly todo card', async () => {
  items = [personal('todo-delete', '삭제할 할 일', '2026-07-14T01:00:00Z')];
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));
  fireEvent.click(screen.getByRole('button', { name: '삭제할 할 일 일정 열기' }));
  fireEvent.click(screen.getByRole('button', { name: '삭제' }));
  fireEvent.click(within(screen.getByRole('dialog', { name: '할 일 삭제 확인' }))
    .getByRole('button', { name: '삭제' }));

  await waitFor(() => expect(screen.queryByRole('dialog', { name: '주간 일정 편집' })).not.toBeInTheDocument());
  await waitFor(() => expect(screen.getByRole('button', { name: '2026년 7월 14일 새 할 일' })).toHaveFocus());
});

it('shows only incomplete items in the remaining view', async () => {
  items = items.map((item) => item.id === 'event-ds' ? { ...item, completed: true } : item);
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');

  fireEvent.click(screen.getByRole('button', { name: '남은 일정' }));

  expect(screen.queryByText('3주차 퀴즈 제출')).not.toBeInTheDocument();
  expect(screen.getAllByText('운영체제 강의').length).toBeGreaterThan(0);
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

it('shows a multi-day all-day item only on its Seoul start date', async () => {
  items = [{
    ...imported('event-retreat', '여름 집중 세미나', '2026-07-13T15:00:00Z', courses[0]),
    endsAt: '2026-07-16T15:00:00Z', allDay: true,
  }];

  render(<DashboardPage />);
  await screen.findAllByText('여름 집중 세미나');

  const startDateCell = screen.getByRole('button', { name: '2026년 7월 14일 선택' }).parentElement!;
  expect(within(startDateCell).getByText('여름 집중 세미나')).toBeInTheDocument();
  ['15', '16', '17'].forEach((day) => {
    const dateCell = screen.getByRole('button', { name: `2026년 7월 ${day}일 선택` }).parentElement!;
    expect(within(dateCell).queryByText('여름 집중 세미나')).not.toBeInTheDocument();
  });
});

it('opens a seven-day weekly calendar and navigates weeks', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));

  const week = screen.getByRole('region', { name: '주간 달력' });
  expect(within(week).getAllByRole('button', { name: /2026년 7월 \d+일 선택/ })).toHaveLength(7);
  expect(within(week).getByRole('button', { name: '이전 주' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '다음 주' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '이번 주' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '보강 공지 일정 열기' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '과제 안내 일정 열기' })).toBeInTheDocument();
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

it('shows a range item once in week with its course on the compact card', async () => {
  items = [{
    ...imported('event-retreat', '여름 집중 세미나', '2026-07-13T15:00:00Z', courses[0]),
    endsAt: '2026-07-16T15:00:00Z', allDay: true,
  }];

  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));
  const week = screen.getByRole('region', { name: '주간 달력' });
  expect(within(week).getAllByRole('button', { name: '여름 집중 세미나 일정 열기' })).toHaveLength(1);

  const dateColumn = within(week).getByRole('button', { name: '2026년 7월 14일 선택' }).closest('article')!;
  fireEvent.click(within(dateColumn).getByRole('button', { name: '여름 집중 세미나 일정 열기' }));
  expect(screen.getByRole('dialog', { name: '주간 일정 편집' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '가져온 일정 상세' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '닫기' }));
  expect(screen.queryByRole('dialog', { name: '주간 일정 편집' })).not.toBeInTheDocument();
  expect(within(dateColumn).getByText('여름 집중 세미나')).toBeInTheDocument();
  expect(within(dateColumn).getByText('자료구조').closest('.overflow-title')).toHaveClass('course-name');
});

it('updates a course color from the shared user palette', async () => {
  render(<DashboardPage />);
  fireEvent.click((await screen.findAllByText('3주차 퀴즈 제출'))[0]);
  const color = screen.getByRole('radio', { name: '#DB2777 색상' });
  fireEvent.click(color);

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/courses/course-ds' && request.method === 'PATCH')).toBe(true));
  expect(color).toBeChecked();
});

it('adds a custom color to the signed-in user palette and reuses it in the todo editor', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '새 할 일' }));
  fireEvent.click(screen.getByRole('button', { name: '커스텀 색상 추가' }));

  const dialog = screen.getByRole('dialog', { name: '커스텀 색상 추가' });
  fireEvent.change(within(dialog).getByLabelText('HEX 색상'), { target: { value: '#654321' } });
  fireEvent.click(within(dialog).getByRole('button', { name: '색상 추가' }));

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/todo-colors' && request.method === 'POST')).toBe(true));
  expect(await screen.findByRole('radio', { name: '#654321 색상' })).toBeInTheDocument();
});

it('keeps the latest palette order when earlier network responses arrive late', async () => {
  deferPaletteReorderResponses = true;
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '새 할 일' }));
  fireEvent.click(screen.getByRole('button', { name: '색상 편집' }));

  dragPaletteColor('#DB2777 색상 이동', '#CA8A04 색상 이동');
  await waitFor(() => expect(paletteOrder()[0]).toBe('#CA8A04'));
  dragPaletteColor('#2563EB 색상 이동', '#CA8A04 색상 이동');
  await waitFor(() => expect(deferredPaletteReorders).toHaveLength(2));
  expect(paletteOrder()[0]).toBe('#2563EB');

  deferredPaletteReorders[1].resolve();
  await waitFor(() => expect(paletteOrder()[0]).toBe('#2563EB'));
  deferredPaletteReorders[0].resolve();
  await waitFor(() => expect(paletteOrder()[0]).toBe('#2563EB'));
});

it('does not restore a deleted custom color from an older reorder response', async () => {
  palette = [...palette, {
    id: 'custom-delete', color: '#654321', builtIn: false, displayOrder: palette.length,
  }];
  deferPaletteReorderResponses = true;
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '새 할 일' }));
  fireEvent.click(screen.getByRole('button', { name: '색상 편집' }));

  dragPaletteColor('#654321 색상 이동', '#DB2777 색상 이동');
  await waitFor(() => expect(deferredPaletteReorders).toHaveLength(1));
  fireEvent.click(screen.getByRole('button', { name: '#654321 색상 삭제' }));
  await waitFor(() =>
    expect(screen.queryByRole('radio', { name: '#654321 색상' })).not.toBeInTheDocument());

  deferredPaletteReorders[0].resolve();
  await waitFor(() =>
    expect(screen.queryByRole('radio', { name: '#654321 색상' })).not.toBeInTheDocument());
});

it('restores only the failed deletion without removing a color added meanwhile', async () => {
  palette = [...palette, {
    id: 'custom-failing-delete', color: '#654321', builtIn: false, displayOrder: palette.length,
  }];
  deferPaletteDeleteFailure = true;
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '새 할 일' }));
  fireEvent.click(screen.getByRole('button', { name: '색상 편집' }));
  fireEvent.click(screen.getByRole('button', { name: '#654321 색상 삭제' }));
  await waitFor(() => expect(resolvePaletteDeleteFailure).not.toBeNull());

  fireEvent.click(screen.getByRole('button', { name: '커스텀 색상 추가' }));
  const dialog = screen.getByRole('dialog', { name: '커스텀 색상 추가' });
  fireEvent.change(within(dialog).getByLabelText('HEX 색상'), { target: { value: '#ABCDEF' } });
  fireEvent.click(within(dialog).getByRole('button', { name: '색상 추가' }));
  expect(await screen.findByRole('radio', { name: '#ABCDEF 색상' })).toBeInTheDocument();

  resolvePaletteDeleteFailure?.();
  expect(await screen.findByRole('radio', { name: '#654321 색상' })).toBeInTheDocument();
  expect(screen.getByRole('radio', { name: '#ABCDEF 색상' })).toBeInTheDocument();
});

it('refetches courses after import and shows a newly imported course event', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  const newCourse = { id: 'course-new', name: '컴퓨터구조', color: '#AA3377' };
  courses = [...courses, newCourse];
  items = [...items, imported('event-new', '파이프라인 과제', '2026-07-14T06:00:00Z', newCourse)];

  fireEvent.click(screen.getByRole('button', { name: 'ICS 연동하기' }));
  fireEvent.change(screen.getByLabelText('ICS 파일'), {
    target: { files: [new File(['BEGIN:VCALENDAR\nEND:VCALENDAR'], 'new-course.ics', { type: 'text/calendar' })] },
  });
  fireEvent.click(screen.getByRole('button', { name: '일정 가져오기' }));

  expect((await screen.findAllByText('파이프라인 과제')).length).toBeGreaterThan(0);
});

it('keeps imported source fields read-only and saves a note', async () => {
  render(<DashboardPage />);
  fireEvent.click((await screen.findAllByText('3주차 퀴즈 제출'))[0]);

  expect(screen.getByLabelText('일정 제목')).toBeDisabled();
  expect(screen.queryByLabelText('일정 날짜')).not.toBeInTheDocument();
  expect(screen.getByText('시작')).toBeInTheDocument();
  const important = screen.getByLabelText('중요 일정');
  expect(important.closest('label')).toHaveClass('important-toggle');
  expect(important.closest('label')).toHaveTextContent('중요 일정');
  fireEvent.click(important);
  await waitFor(() => expect(items.find((item) => item.id === 'event-ds')?.important).toBe(true));
  fireEvent.change(screen.getByLabelText('메모'), { target: { value: '복습하기' } });
  fireEvent.click(screen.getByRole('button', { name: '메모 저장' }));

  await waitFor(() => expect(items.find((item) => item.id === 'event-ds')?.note).toBe('복습하기'));
});

it('preserves an imported note when completing and completion when saving a note', async () => {
  items = items.map((item) => item.id === 'event-os' ? { ...item, note: '기존 메모' } : item);
  render(<DashboardPage />);
  await screen.findAllByText('운영체제 강의');
  fireEvent.click(screen.getByLabelText('운영체제 강의 완료'));
  await waitFor(() => expect(items.find((item) => item.id === 'event-os')).toMatchObject({
    completed: true, note: '기존 메모',
  }));

  fireEvent.click(screen.getAllByText('운영체제 강의')[0]);
  fireEvent.change(screen.getByLabelText('메모'), { target: { value: '새 메모' } });
  fireEvent.click(screen.getByRole('button', { name: '메모 저장' }));

  await waitFor(() => expect(items.find((item) => item.id === 'event-os')).toMatchObject({
    completed: true, note: '새 메모',
  }));
});

it('creates, edits, and deletes a personal todo', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '새 할 일' }));
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '책 반납' } });
  fireEvent.change(screen.getByLabelText('부가 설명 또는 과목명'), { target: { value: '자료구조' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));
  expect(await screen.findByRole('button', { name: '책 반납' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '7월 14일 일정' })).toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: '할 일 편집' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '책 반납 할 일 열기' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '책 반납' }));
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '도서관 책 반납' } });
  fireEvent.click(screen.getByRole('button', { name: '변경 저장' }));
  expect(await screen.findByRole('button', { name: '도서관 책 반납' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '삭제' }));
  fireEvent.click(within(screen.getByRole('dialog', { name: '할 일 삭제 확인' }))
    .getByRole('button', { name: '삭제' }));
  await waitFor(() => expect(screen.queryByRole('button', { name: '도서관 책 반납' })).not.toBeInTheDocument());
});

it('creates a fully detailed todo from the library action in a centered dialog', async () => {
  render(<DashboardPage />);
  await screen.findByRole('heading', { name: '세린더' });
  fireEvent.click(screen.getByRole('button', { name: '새 Todo' }));

  const dialog = screen.getByRole('dialog', { name: 'Todo 보관함 새 할 일' });
  fireEvent.change(within(dialog).getByLabelText('할 일 제목'), { target: { value: '읽을 논문' } });
  fireEvent.change(within(dialog).getByLabelText('부가 설명 또는 과목명'), { target: { value: '운영체제' } });
  fireEvent.change(within(dialog).getByLabelText('종료 날짜'), { target: { value: '2026-07-18' } });
  fireEvent.click(within(dialog).getByRole('button', { name: '할 일 저장' }));

  expect(await screen.findByRole('button', { name: '읽을 논문 할 일 열기' })).toBeInTheDocument();
  expect(screen.queryByRole('dialog', { name: 'Todo 보관함 새 할 일' })).not.toBeInTheDocument();
  const createRequest = requests.find((request) =>
    new URL(request.url).pathname === '/api/todos/library' && request.method === 'POST')!;
  await expect(createRequest.clone().json()).resolves.toMatchObject({
    title: '읽을 논문', subject: '운영체제', dueAt: '2026-07-14', endsAt: '2026-07-19',
  });
});

it('keeps a user-arranged order when completion responses omit date placement data', async () => {
  resetPositionOnCompletion = true;
  items = [
    personal('todo-first', '먼저 둔 일', '2026-07-14T03:00:00Z', {
      displayOrder: 0, displayOrderByDate: { '2026-07-14': 0 },
    }),
    personal('todo-second', '나중에 둔 일', '2026-07-14T01:00:00Z', {
      displayOrder: 1, displayOrderByDate: { '2026-07-14': 1 },
    }),
  ];
  render(<DashboardPage />);
  await screen.findByRole('checkbox', { name: '먼저 둔 일 완료' });
  const cardOrder = () => Array.from(document.querySelectorAll('#dashboard-selected-day .today-item'))
    .map((card) => card.getAttribute('aria-label'));
  expect(cardOrder()).toEqual(['먼저 둔 일 일정', '나중에 둔 일 일정']);

  fireEvent.click(screen.getByRole('checkbox', { name: '먼저 둔 일 완료' }));
  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/todos/todo-first' && request.method === 'PATCH')).toBe(true));
  expect(cardOrder()).toEqual(['먼저 둔 일 일정', '나중에 둔 일 일정']);
});

it('does not offer deletion for an imported event context menu', async () => {
  render(<DashboardPage />);
  const importedCard = await screen.findByRole('button', { name: '운영체제 강의' });
  fireEvent.contextMenu(importedCard, { clientX: 20, clientY: 30 });
  expect(screen.queryByRole('menuitem', { name: '삭제' })).not.toBeInTheDocument();
  expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/events/event-os'
    && request.method === 'DELETE')).toBe(false);
});

it('loads, collapses, creates, and renames todo folders', async () => {
  todoLibrary = [personal('todo-study', '시험 준비', '2030-07-14T00:00:00Z', {
    folderId: 'folder-study', folderName: '학업',
  })];
  render(<DashboardPage />);
  expect(await screen.findByRole('button', { name: '시험 준비 할 일 열기' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '학업 폴더 접기' }));
  expect(await screen.findByLabelText('학업 미완료 1개')).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '새 Todo 폴더' }));
  fireEvent.change(screen.getByLabelText('새 폴더 이름'), { target: { value: '개인' } });
  fireEvent.submit(screen.getByLabelText('새 폴더 이름').closest('form')!);
  expect(await screen.findByRole('button', { name: '개인 폴더 접기' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '개인 폴더 이름 변경' }));
  fireEvent.change(screen.getByLabelText('개인 폴더 이름'), { target: { value: '생활' } });
  fireEvent.submit(screen.getByLabelText('개인 폴더 이름').closest('form')!);
  expect(await screen.findByRole('button', { name: '생활 폴더 접기' })).toBeInTheDocument();
});

it('moves a sidebar todo onto a month date and persists native day ordering for todos and imported events', async () => {
  items = [
    personal('todo-first', '첫 번째', '2026-07-14T01:00:00Z', { displayOrder: 0 }),
    { ...imported('event-second', '두 번째', '2026-07-14T02:00:00Z', courses[0]), displayOrder: 1 },
  ];
  todoLibrary = items.filter((item) => item.type === 'PERSONAL_TODO');
  render(<DashboardPage />);
  const orderDrag = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('IMPORTED_EVENT:event-second'), effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart(await screen.findByRole('listitem', { name: '두 번째 일정' }), { dataTransfer: orderDrag });
  const firstSlot = screen.getByLabelText('첫 번째 일정 앞에 놓기');
  fireEvent.dragEnter(firstSlot, { dataTransfer: orderDrag });
  fireEvent.drop(firstSlot, { dataTransfer: orderDrag });
  await waitFor(() => {
    const reorderRequests = requests.filter((request) =>
      new URL(request.url).pathname === '/api/calendar-items/reorder' && request.method === 'POST');
    expect(reorderRequests).toHaveLength(1);
  });
  const reorder = requests.find((request) => new URL(request.url).pathname === '/api/calendar-items/reorder')!;
  await expect(reorder.clone().json()).resolves.toEqual({
    date: '2026-07-14',
    items: [
      { type: 'IMPORTED_EVENT', id: 'event-second', displayOrder: 0 },
      { type: 'PERSONAL_TODO', id: 'todo-first', displayOrder: 1 },
    ],
  });

  const dragData = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:todo-first'), effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart((await screen.findByRole('button', { name: '첫 번째 할 일 열기' })).closest('li')!, { dataTransfer: dragData });
  const requestCountBeforeMove = requests.length;
  fireEvent.drop(screen.getByLabelText('2026-07-18 Todo 놓기'), { dataTransfer: dragData });
  await waitFor(async () => {
    const movePatches = requests.slice(requestCountBeforeMove).filter((request) =>
      new URL(request.url).pathname === '/api/calendar-items/PERSONAL_TODO/todo-first/placement'
      && request.method === 'PATCH');
    const bodies = await Promise.all(movePatches.map((request) => request.clone().json() as Promise<Record<string, unknown>>));
    expect(bodies).toContainEqual(expect.objectContaining({
      scheduledDate: '2026-07-18', folderId: null,
    }));
  });
});

it('moves a weekly card into the exact slot of another day', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '주간 확대' }));
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue(''),
    effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart(screen.getByRole('listitem', { name: '운영체제 강의 일정' }), { dataTransfer });
  const slot = screen.getByLabelText('보강 공지 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  fireEvent.drop(slot, { dataTransfer });

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/calendar-items/IMPORTED_EVENT/event-os/placement'
    && request.method === 'PATCH')).toBe(true));
  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/calendar-items/reorder'
    && request.method === 'POST')).toBe(true));
  const reorder = requests.filter((request) =>
    new URL(request.url).pathname === '/api/calendar-items/reorder').at(-1)!;
  await expect(reorder.clone().json()).resolves.toEqual({
    date: '2026-07-15',
    items: [
      { type: 'IMPORTED_EVENT', id: 'event-os', displayOrder: 0 },
      { type: 'IMPORTED_EVENT', id: 'event-1', displayOrder: 1 },
      { type: 'IMPORTED_EVENT', id: 'event-2', displayOrder: 2 },
      { type: 'IMPORTED_EVENT', id: 'event-3', displayOrder: 3 },
      { type: 'IMPORTED_EVENT', id: 'event-4', displayOrder: 4 },
    ],
  });
});

it('archives any scheduled calendar card into the root temporary library', async () => {
  render(<DashboardPage />);
  const card = await screen.findByRole('listitem', { name: '운영체제 강의 일정' });
  fireEvent.contextMenu(card, { clientX: 20, clientY: 30 });
  fireEvent.click(screen.getByRole('menuitem', { name: '보관' }));

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/calendar-items/IMPORTED_EVENT/event-os/placement'
    && request.method === 'PATCH')).toBe(true));
  const archiveRequest = requests.find((request) =>
    new URL(request.url).pathname === '/api/calendar-items/IMPORTED_EVENT/event-os/placement')!;
  await expect(archiveRequest.clone().json()).resolves.toEqual({
    scheduledDate: null, folderId: null, displayOrder: 0,
  });
  expect(await screen.findByRole('button', { name: '운영체제 강의 할 일 열기' })).toBeInTheDocument();
});

it('loads the full todo library independently from the visible calendar range', async () => {
  todoLibrary = [personal('todo-future', '먼 훗날 할 일', '2035-01-01T00:00:00Z', {
    folderId: 'folder-study', folderName: '학업',
  })];
  render(<DashboardPage />);
  expect(await screen.findByRole('button', { name: '먼 훗날 할 일 할 일 열기' })).toBeInTheDocument();
  expect(requests.some((request) => new URL(request.url).pathname === '/api/calendar-items/library')).toBe(true);
});

it('manages a masked ICS subscription and refreshes calendar data', async () => {
  render(<DashboardPage />);
  await screen.findByRole('heading', { name: '세린더' });
  const calendarReads = () => requests.filter((request) =>
    new URL(request.url).pathname === '/api/calendar-items' && request.method === 'GET').length;
  let previousReads = calendarReads();
  expect(screen.queryByLabelText('ICS 구독 URL')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'ICS 연동하기' }));
  fireEvent.click(screen.getByRole('tab', { name: 'URL 자동 구독' }));
  const url = screen.getByLabelText('ICS 구독 URL');
  fireEvent.change(url, { target: { value: 'https://example.com/private.ics' } });
  fireEvent.click(screen.getByRole('button', { name: '자동 구독 시작' }));
  expect(await screen.findByText('https://••••••')).toBeInTheDocument();
  await waitFor(() => expect(calendarReads()).toBeGreaterThan(previousReads));
  previousReads = calendarReads();
  fireEvent.click(screen.getByRole('button', { name: '지금 새로고침' }));
  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/calendar-subscriptions/refresh' && request.method === 'POST')).toBe(true));
  await waitFor(() => expect(calendarReads()).toBeGreaterThan(previousReads));
  previousReads = calendarReads();
  fireEvent.click(screen.getByRole('button', { name: '구독 삭제' }));
  expect(await screen.findByLabelText('ICS 구독 URL')).toBeInTheDocument();
  await waitFor(() => expect(calendarReads()).toBeGreaterThan(previousReads));
});

it('reloads calendar data after importing a file from the integration dialog', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  const readsBeforeImport = requests.filter((request) =>
    new URL(request.url).pathname === '/api/calendar-items' && request.method === 'GET').length;

  fireEvent.click(screen.getByRole('button', { name: 'ICS 연동하기' }));
  fireEvent.change(screen.getByLabelText('ICS 파일'), {
    target: { files: [new File(['BEGIN:VCALENDAR\nEND:VCALENDAR'], 'new.ics', { type: 'text/calendar' })] },
  });
  fireEvent.click(screen.getByRole('button', { name: '일정 가져오기' }));

  await screen.findByText('가져오기가 완료되었습니다.');
  await waitFor(() => expect(requests.filter((request) =>
    new URL(request.url).pathname === '/api/calendar-items' && request.method === 'GET').length).toBeGreaterThan(readsBeforeImport));
});

it('connects eCampus schedules and refreshes calendar and subscription data', async () => {
  render(<DashboardPage />);
  await screen.findByRole('heading', { name: '세린더' });
  const calendarReads = () => requests.filter((request) =>
    new URL(request.url).pathname === '/api/calendar-items'
    && request.method === 'GET').length;
  const readsBeforeSync = calendarReads();
  const subscriptionReads = () => requests.filter((request) =>
    new URL(request.url).pathname === '/api/calendar-subscriptions'
    && request.method === 'GET').length;
  const subscriptionReadsBeforeSync = subscriptionReads();

  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결' }));
  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'secret-password' },
  });
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'eCampus 일정 연결' }));

  expect(await screen.findByText('일정 연결이 완료됐어요')).toBeInTheDocument();
  const syncRequest = requests.find((request) =>
    new URL(request.url).pathname === '/api/ecampus/schedules/connect'
    && request.method === 'POST');
  expect(syncRequest).toBeDefined();
  await expect(syncRequest!.clone().json()).resolves.toEqual({
    studentId: '22010000',
    password: 'secret-password',
  });
  await waitFor(() => expect(calendarReads()).toBeGreaterThan(readsBeforeSync));
  await waitFor(() => expect(subscriptionReads()).toBeGreaterThan(subscriptionReadsBeforeSync));
});

it('imports eCampus documents without reloading calendar data', async () => {
  render(<DashboardPage />);
  await screen.findByRole('heading', { name: '세린더' });
  const calendarReads = () => requests.filter((request) =>
    new URL(request.url).pathname === '/api/calendar-items'
    && request.method === 'GET').length;
  const readsBeforeSync = calendarReads();

  fireEvent.click(screen.getByRole('button', { name: '검색 자료 가져오기' }));
  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'secret-password' },
  });
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: '검색 자료 가져오기' }));

  expect(await screen.findByText('검색 자료를 가져왔어요')).toBeInTheDocument();
  expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/ecampus/documents/sync'
    && request.method === 'POST')).toBe(true);
  expect(calendarReads()).toBe(readsBeforeSync);
});

it('opens an ephemeral Serinder AI panel without changing calendar state', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  const calendarReadsBefore = requests.filter((request) =>
    new URL(request.url).pathname === '/api/calendar-items').length;

  fireEvent.click(screen.getByRole('button', { name: 'Serinder AI' }));
  expect(screen.getByRole('dialog', { name: 'Serinder AI' })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '과제 제출 형식이 뭐야?' },
  });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByText('PDF와 소스 코드를 제출해야 해요.')).toBeInTheDocument();
  const aiRequest = requests.find((request) =>
    new URL(request.url).pathname === '/api/ai/questions'
    && request.method === 'POST');
  expect(aiRequest).toBeDefined();
  await expect(aiRequest!.clone().json()).resolves.toEqual({
    question: '과제 제출 형식이 뭐야?',
  });
  expect(requests.filter((request) =>
    new URL(request.url).pathname === '/api/calendar-items').length)
    .toBe(calendarReadsBefore);

  fireEvent.click(screen.getByRole('button', { name: 'Serinder AI 닫기' }));
  expect(screen.queryByRole('dialog', { name: 'Serinder AI' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Serinder AI' }));
  expect(screen.getByLabelText('Serinder AI 질문')).toHaveValue('');
  expect(screen.queryByText('PDF와 소스 코드를 제출해야 해요.')).not.toBeInTheDocument();
});

it('rolls an optimistic completion back when the API fails', async () => {
  failCompletion = true;
  render(<DashboardPage />);
  await screen.findAllByText('운영체제 강의');
  const checkbox = screen.getByLabelText('운영체제 강의 완료');
  fireEvent.click(checkbox);

  expect(await screen.findByRole('alert')).toHaveTextContent('완료 상태를 저장하지 못했습니다.');
  expect(checkbox).not.toBeChecked();
  expect(screen.getByText('0 / 2 완료')).toBeInTheDocument();
});

it('shows an empty date without persisting a todo draft after session expiry', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 16일 선택' }));
  expect(screen.getByText('일정이 없습니다.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '새 할 일' }));
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '로그인 뒤 이어쓰기' } });
  fireEvent.change(screen.getByLabelText('메모'), { target: { value: '임시 메모' } });
  expireTodoSession = true;
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('로그인 후 다시 시도');
  expect(sessionStorage.getItem('serinder.todo-draft')).toBeNull();
  expect(screen.getByLabelText('할 일 제목')).toHaveValue('로그인 뒤 이어쓰기');
});

async function handleFetch(input: RequestInfo | URL, init?: RequestInit) {
  const request = new Request(input, init);
  requests.push(request.clone());
  const { pathname } = new URL(request.url);
  if (pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
  if (pathname === '/api/calendar-imports' && request.method === 'POST') {
    return json({ created: 1, updated: 0, archived: 0, restored: 0, skipped: 0, skippedEvents: [] });
  }
  if (pathname === '/api/ecampus/schedules/connect' && request.method === 'POST') {
    return json({ scheduleCount: 9, autoRefreshEnabled: true });
  }
  if (pathname === '/api/ecampus/documents/sync' && request.method === 'POST') {
    return json({ documentCount: 22, partial: false });
  }
  if (pathname === '/api/ai/questions' && request.method === 'POST') {
    return json({
      answer: 'PDF와 소스 코드를 제출해야 해요.',
      sources: [{
        courseName: '운영체제',
        title: '과제 2 안내',
        url: 'https://ecampus.sejong.ac.kr/mod/assign/view.php?id=123',
      }],
    });
  }
  if (pathname === '/api/courses' && request.method === 'GET') return json(courses);
  if (pathname === '/api/todo-colors' && request.method === 'GET') return json(palette);
  if (pathname === '/api/todo-colors' && request.method === 'POST') {
    const body = await request.json() as { color: string };
    const created = { id: `custom-${palette.length}`, color: body.color, builtIn: false, displayOrder: palette.length };
    palette = [...palette, created];
    return json(created, 201);
  }
  if (pathname === '/api/todo-colors/reorder' && request.method === 'PUT') {
    const body = await request.json() as { ids: string[] };
    const byId = new Map(palette.map((entry) => [entry.id, entry]));
    const reordered = body.ids.map((id, displayOrder) => ({ ...byId.get(id)!, displayOrder }));
    palette = reordered;
    if (deferPaletteReorderResponses) {
      return new Promise<Response>((resolve) => {
        deferredPaletteReorders.push({
          ids: body.ids,
          resolve: () => resolve(json(reordered)),
        });
      });
    }
    return json(reordered);
  }
  if (pathname.startsWith('/api/todo-colors/') && request.method === 'DELETE') {
    const id = pathname.split('/').at(-1)!;
    if (deferPaletteDeleteFailure) {
      return new Promise<Response>((resolve) => {
        resolvePaletteDeleteFailure = () => resolve(jsonError(500));
      });
    }
    palette = palette.filter((entry) => entry.id !== id);
    return new Response(null, { status: 204 });
  }
  if (pathname === '/api/recurring-schedules' && request.method === 'GET') return json([]);
  if (pathname === '/api/calendar-items/library' && request.method === 'GET') return json(todoLibrary);
  if (pathname === '/api/calendar-subscriptions' && request.method === 'GET') return json(subscription);
  if (pathname === '/api/calendar-subscriptions' && request.method === 'PUT') {
    subscription = { configured: true, maskedUrl: 'https://••••••', active: true };
    return json(subscription);
  }
  if (pathname === '/api/calendar-subscriptions/refresh' && request.method === 'POST') {
    subscription = { ...subscription, lastRefreshedAt: '2026-07-18T00:00:00Z', created: 1, updated: 0 };
    return json(subscription);
  }
  if (pathname === '/api/calendar-subscriptions' && request.method === 'DELETE') {
    subscription = { configured: false };
    return new Response(null, { status: 204 });
  }
  if (pathname === '/api/todo-folders' && request.method === 'GET') return json(folders);
  if (pathname === '/api/todo-folders' && request.method === 'POST') {
    const body = await request.json() as { name: string };
    const created = { id: `folder-${body.name}`, name: body.name, collapsed: false, displayOrder: folders.length };
    folders = [...folders, created];
    return json(created, 201);
  }
  if (pathname.startsWith('/api/todo-folders/') && request.method === 'PATCH') {
    const id = pathname.split('/').at(-1)!;
    const patch = await request.json() as Partial<TodoFolder>;
    folders = folders.map((folder) => folder.id === id ? { ...folder, ...patch } : folder);
    return json(folders.find((folder) => folder.id === id));
  }
  if (pathname.startsWith('/api/todo-folders/') && request.method === 'DELETE') {
    const id = pathname.split('/').at(-1)!;
    folders = folders.filter((folder) => folder.id !== id);
    items = items.flatMap((item) => item.folderId !== id ? [item]
      : item.type === 'PERSONAL_TODO' ? [] : [{ ...item, folderId: null, folderName: null }]);
    todoLibrary = todoLibrary.flatMap((item) => item.folderId !== id ? [item]
      : item.type === 'PERSONAL_TODO' ? [] : [{ ...item, folderId: null, folderName: null }]);
    return new Response(null, { status: 204 });
  }
  if (pathname === '/api/calendar-items') return json(items);
  if (pathname.startsWith('/api/calendar-items/') && pathname.endsWith('/placement')
      && request.method === 'PATCH') {
    const [, , , type, id] = pathname.split('/');
    const placement = await request.json() as {
      scheduledDate: string | null; folderId: string | null; displayOrder: number;
    };
    const source = [...items, ...todoLibrary].find((item) => item.type === type && item.id === id)!;
    const updated: CalendarItem = {
      ...source, scheduledDate: placement.scheduledDate, inLibrary: placement.scheduledDate === null,
      userModified: true, folderId: placement.folderId, displayOrder: placement.displayOrder,
      startsAt: placement.scheduledDate
        ? `${placement.scheduledDate}${source.startsAt.slice(10)}` : source.startsAt,
    };
    items = placement.scheduledDate
      ? [...items.filter((item) => item.id !== id || item.type !== type), updated]
      : items.filter((item) => item.id !== id || item.type !== type);
    todoLibrary = placement.scheduledDate === null
      ? [...todoLibrary.filter((item) => item.id !== id || item.type !== type), updated]
      : todoLibrary.filter((item) => item.id !== id || item.type !== type);
    return json(updated);
  }
  if (pathname === '/api/calendar-items/reorder' && request.method === 'POST') return new Response(null, { status: 204 });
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
    const updated = items.find((item) => item.id === id)!;
    return json(resetPositionOnCompletion && 'completed' in patch
      ? { ...updated, startsAt: '2026-07-30T00:00:00Z', displayOrder: 999, displayOrderByDate: {} }
      : updated);
  }
  if (pathname === '/api/todos' && request.method === 'POST') {
    if (expireTodoSession) return json({ code: 'UNAUTHORIZED', message: 'expired', fieldErrors: {}, traceId: 'trace-auth' }, 401);
    const body = await request.json() as { title: string; subject: string | null; note: string; dueAt: string; endsAt: string | null; allDay: boolean;
      color: string; important: boolean; folderId: string | null };
    const created: CalendarItem = {
      type: 'PERSONAL_TODO', id: 'todo-new', title: body.title, note: body.note,
      startsAt: body.allDay ? `${body.dueAt}T00:00:00Z` : body.dueAt, endsAt: body.endsAt, allDay: body.allDay,
      completed: false, completedAt: null, color: body.color, courseId: null, courseName: body.subject ?? '미분류•기타',
      important: body.important, folderId: body.folderId,
      folderName: folders.find((folder) => folder.id === body.folderId)?.name ?? null, displayOrder: 0,
      displayOrderByDate: {},
    };
    items = [...items, created];
    return json(created, 201);
  }
  if (pathname === '/api/todos/library' && request.method === 'POST') {
    const body = await request.json() as { title: string; subject: string | null; note: string; dueAt: string;
      endsAt: string | null; allDay: boolean; color: string; important: boolean; folderId: string | null };
    const created: CalendarItem = {
      type: 'PERSONAL_TODO', id: 'todo-library-new', title: body.title, note: body.note,
      startsAt: body.allDay ? `${body.dueAt}T00:00:00Z` : body.dueAt, endsAt: body.endsAt,
      allDay: body.allDay, completed: false, completedAt: null, color: body.color,
      courseId: null, courseName: body.subject ?? '미분류•기타', important: body.important,
      folderId: body.folderId, folderName: null, displayOrder: 0, displayOrderByDate: {},
      scheduledDate: null, inLibrary: true, userModified: true,
    };
    todoLibrary = [...todoLibrary, created];
    return json(created, 201);
  }
  if (pathname.startsWith('/api/todos/') && request.method === 'PATCH') {
    const id = pathname.split('/').at(-1)!;
    const patch = await request.json() as Partial<CalendarItem> & { dueAt?: string };
    items = items.map((item) => item.id === id ? {
      ...item, ...patch, startsAt: patch.dueAt ?? item.startsAt,
      folderName: patch.folderId === undefined ? item.folderName
        : folders.find((folder) => folder.id === patch.folderId)?.name ?? null,
    } : item);
    todoLibrary = todoLibrary.map((item) => item.id === id ? {
      ...item, ...patch, startsAt: patch.dueAt ?? item.startsAt,
      folderName: patch.folderId === undefined ? item.folderName
        : folders.find((folder) => folder.id === patch.folderId)?.name ?? null,
    } : item);
    const updated = items.find((item) => item.id === id) ?? todoLibrary.find((item) => item.id === id);
    return json(resetPositionOnCompletion && 'completed' in patch
      ? { ...updated, startsAt: '2026-07-30T00:00:00Z', displayOrder: 999, displayOrderByDate: {} }
      : updated);
  }
  if (pathname.startsWith('/api/todos/') && request.method === 'DELETE') {
    const id = pathname.split('/').at(-1)!;
    items = items.filter((item) => item.id !== id);
    todoLibrary = todoLibrary.filter((item) => item.id !== id);
    return new Response(null, { status: 204 });
  }
  throw new Error(`Unhandled ${request.method} ${pathname}`);
}

function imported(id: string, title: string, startsAt: string, course: Course): CalendarItem {
  return { type: 'IMPORTED_EVENT', id, title, startsAt, endsAt: null, allDay: false,
    completed: false, completedAt: null, note: null, color: course.color,
    courseId: course.id, courseName: course.name, important: false, folderId: null,
    folderName: null, displayOrder: 0, displayOrderByDate: {} };
}

function personal(id: string, title: string, startsAt: string, overrides: Partial<CalendarItem> = {}): CalendarItem {
  return { type: 'PERSONAL_TODO', id, title, startsAt, endsAt: null, allDay: false,
    completed: false, completedAt: null, note: null, color: '#7B2336',
    courseId: null, courseName: null, important: false, folderId: null,
    folderName: null, displayOrder: 0, displayOrderByDate: {}, ...overrides };
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function jsonError(status: number) {
  return json({ code: 'REQUEST_FAILED', message: 'failed', fieldErrors: {}, traceId: 'trace-dashboard' }, status);
}

function dragPaletteColor(sourceLabel: string, targetLabel: string) {
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  const source = screen.getByLabelText(sourceLabel);
  const target = screen.getByLabelText(targetLabel);
  const swatches = screen.getAllByLabelText(/ 색상 이동$/);
  const sourceIndex = swatches.indexOf(source);
  const targetIndex = swatches.indexOf(target);
  const insertionIndex = sourceIndex < targetIndex ? targetIndex + 1 : targetIndex;
  fireEvent.dragStart(source, { dataTransfer });
  const slot = screen.getByLabelText(`${insertionIndex + 1}번째 색상 위치`);
  fireEvent.dragEnter(slot, { dataTransfer });
  fireEvent.drop(slot, { dataTransfer });
}

function paletteOrder() {
  return Array.from(document.querySelectorAll<HTMLInputElement>(
    '.todo-palette-swatches input[type="radio"]',
  )).map((input) => input.value);
}
