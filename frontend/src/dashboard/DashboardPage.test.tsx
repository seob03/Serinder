import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { CalendarItem, Course, TodoColor } from '../api/calendar';
import { DashboardPage, mergeCalendarItems } from './DashboardPage';

let items: CalendarItem[];
let todoLibrary: CalendarItem[];
let courses: Course[];
let palette: TodoColor[];
let failCompletion = false;
let expireTodoSession = false;
let resetPositionOnCompletion = false;
const requests: Request[] = [];
const originalScrollIntoView = HTMLElement.prototype.scrollIntoView;
const originalInnerWidth = window.innerWidth;

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date('2026-07-14T03:00:00Z'));
  document.cookie = 'XSRF-TOKEN=csrf-token; Path=/';
  sessionStorage.clear();
  failCompletion = false;
  expireTodoSession = false;
  resetPositionOnCompletion = false;
  requests.length = 0;
  courses = [
    { id: 'course-ds', name: '자료구조', color: '#2563EB' },
    { id: 'course-os', name: '운영체제', color: '#16A34A' },
  ];
  palette = [
    { id: 'burgundy', label: '기본 색상 1', color: '#7B2336', displayOrder: 0 },
    { id: 'blue', label: '기본 색상 2', color: '#2563EB', displayOrder: 1 },
  ];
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
  Object.defineProperty(window, 'innerWidth', {
    configurable: true, writable: true, value: originalInnerWidth,
  });
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', {
    configurable: true, writable: true, value: originalScrollIntoView,
  });
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('collapses the mini calendar on mobile after choosing a date', async () => {
  Object.defineProperty(window, 'innerWidth', {
    configurable: true, writable: true, value: 600,
  });
  render(<DashboardPage />);

  const toggle = screen.getByRole('button', { name: '미니 달력 열기' });
  fireEvent.click(toggle);
  fireEvent.click(await screen.findByRole('button', { name: '2026년 7월 21일, 일정 없음' }));

  expect(toggle).toHaveAttribute('aria-expanded', 'false');
  const panel = document.querySelector<HTMLElement>('#mini-calendar-panel')!;
  expect(panel).toHaveAttribute('data-open', 'false');
  expect(within(panel).getByRole('region', { name: '과목별 Todo' })).toBeInTheDocument();
  expect(screen.getByRole('region', { name: '2026년 7월 21일 할 일' })).toHaveClass('selected-day');
});

it('renders a mini month navigator beside the weekly agenda', async () => {
  render(<DashboardPage />);

  expect(await screen.findByRole('region', { name: '주간 달력' })).toBeInTheDocument();
  expect(screen.getByLabelText('날짜 탐색')).toBeInTheDocument();
  expect(screen.queryByRole('region', { name: '월간 달력' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '날짜 상세 접기' })).not.toBeInTheDocument();
});

it('places course Todo progress under the mini calendar and forwards connection requests', async () => {
  const onOpenIntegrations = vi.fn();
  const { container } = render(<DashboardPage onOpenIntegrations={onOpenIntegrations} />);

  await screen.findByRole('region', { name: '주간 달력' });
  const panel = container.querySelector<HTMLElement>('#mini-calendar-panel')!;
  expect(within(panel).getByLabelText('날짜 탐색')).toBeInTheDocument();
  expect(within(panel).getByRole('region', { name: '과목별 Todo' })).toBeInTheDocument();

  fireEvent.click(within(panel).getByRole('button', { name: 'eCampus 일정 연동하기' }));

  expect(onOpenIntegrations).toHaveBeenCalledTimes(1);
});

it('opens a different month week and scrolls to a date chosen in the mini calendar', async () => {
  const scrollIntoView = vi.fn();
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', {
    configurable: true, writable: true, value: scrollIntoView,
  });
  render(<DashboardPage />);

  fireEvent.click(await screen.findByRole('button', { name: '다음 달' }));
  fireEvent.click(await screen.findByRole('button', { name: '2026년 8월 3일, 일정 없음' }));

  await waitFor(() => expect(screen.getByRole('region', { name: '2026년 8월 3일 할 일' }))
    .toHaveClass('selected-day'));
  expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth', block: 'start' });
});

it('keeps the current agenda week when only the mini calendar month changes', async () => {
  render(<DashboardPage />);
  expect(await screen.findByRole('region', { name: '2026년 7월 14일 할 일' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '다음 달' }));

  expect(screen.getByRole('region', { name: '2026년 7월 14일 할 일' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '2026년 8월' })).toBeInTheDocument();
});

it('deduplicates overlapping month and week responses', () => {
  const shared = imported('event-shared', '중복 일정', '2026-07-14T01:00:00Z', courses[0]);
  expect(mergeCalendarItems([[shared], [shared]])).toEqual([shared]);
});

it('still selects a date when optional scrolling browser APIs are unavailable', async () => {
  vi.stubGlobal('matchMedia', undefined);
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', {
    configurable: true, writable: true, value: undefined,
  });
  render(<DashboardPage />);

  fireEvent.click(await screen.findByRole('button', { name: '2026년 7월 21일, 일정 없음' }));

  expect(screen.getByRole('region', { name: '2026년 7월 21일 할 일' })).toHaveClass('selected-day');
});

it('keeps courses out of the sidebar and completes an imported item', async () => {
  render(<DashboardPage />);
  expect((await screen.findAllByText('3주차 퀴즈 제출')).length).toBeGreaterThan(0);

  expect(screen.queryByRole('heading', { name: '강좌' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByLabelText('운영체제 강의 완료'));

  expect(await screen.findByText('· 1개 완료')).toBeInTheDocument();
  await waitFor(() => expect(requests.filter((request) =>
    new URL(request.url).pathname === '/api/courses/todo-progress').length).toBe(2));
});

it('uses a temporary unplanned Todo drawer', async () => {
  todoLibrary = [personal('todo-library', '나중에 할 일', '2030-07-14T00:00:00Z')];
  render(<DashboardPage />);

  expect(await screen.findByRole('button', { name: '보관함 1' })).toBeInTheDocument();
  expect(screen.queryByRole('complementary', { name: '캘린더 보조 패널' })).not.toBeInTheDocument();
  expect(screen.queryByText('학업')).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '보관함 1' }));
  expect(screen.getByRole('dialog', { name: '보관함' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '나중에 할 일 할 일 열기' })).toBeInTheDocument();
});

it('keeps the calendar rendered without a loading message while changing ranges', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');

  fireEvent.click(screen.getByRole('button', { name: '다음 달' }));
  expect(screen.getByRole('region', { name: '주간 달력' })).toBeInTheDocument();
  expect(screen.getByLabelText('날짜 탐색')).toBeInTheDocument();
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

it('closes an unsaved editor when selecting another date', async () => {
  items = [personal('todo-edit', '편집할 할 일', '2026-07-14T01:00:00Z')];
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '편집할 할 일 일정 열기' }));
  expect(screen.getByRole('heading', { name: '할 일 편집' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 15일, 일정 없음' }));

  expect(screen.queryByRole('heading', { name: '할 일 편집' })).not.toBeInTheDocument();
  expect(screen.getByRole('region', { name: '주간 달력' })).toBeInTheDocument();
});

it('uses the full weekly board for seven checkable day columns with compact add actions', async () => {
  render(<DashboardPage />);
  await screen.findByRole('checkbox', { name: '3주차 퀴즈 제출 완료' });

  const week = screen.getByRole('region', { name: '주간 달력' });
  expect(screen.getByRole('button', { name: '캘린더' }).closest('.calendar-workspace-header')).not.toBeNull();
  expect(within(week).getAllByRole('region', { name: /2026년 7월 \d+일 할 일/ })).toHaveLength(7);
  expect(within(week).getByRole('checkbox', { name: '3주차 퀴즈 제출 완료' })).toBeInTheDocument();
  const addButton = within(week).getByRole('button', { name: '2026년 7월 14일 새 할 일' });
  const dateButton = within(week).getByRole('button', { name: '2026년 7월 14일 선택' });
  expect(addButton).toHaveClass('week-add-todo');
  expect(addButton.parentElement).toBe(dateButton.parentElement);
});

it('opens a centered editor for the date-specific weekly add action', async () => {
  render(<DashboardPage />);
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 16일 새 할 일' }));

  const dialog = screen.getByRole('dialog', { name: '주간 새 할 일' });
  expect(within(dialog).getByRole('heading', { name: '새 할 일' })).toBeInTheDocument();
  expect(within(dialog).getByLabelText('할 일 날짜')).toHaveValue('2026-07-16');
});

it('completes an imported event directly in weekly focus', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('checkbox', { name: '3주차 퀴즈 제출 완료' }));

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/events/event-ds/state' && request.method === 'PATCH')).toBe(true));
});

it('returns focus to the date add action after deleting a weekly todo card', async () => {
  items = [personal('todo-delete', '삭제할 할 일', '2026-07-14T01:00:00Z')];
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '삭제할 할 일 일정 열기' }));
  fireEvent.click(screen.getByRole('button', { name: '삭제' }));
  fireEvent.click(within(screen.getByRole('dialog', { name: '할 일 삭제 확인' }))
    .getByRole('button', { name: '삭제' }));

  await waitFor(() => expect(screen.queryByRole('dialog', { name: '주간 일정 편집' })).not.toBeInTheDocument());
  await waitFor(() => expect(screen.getByRole('button', { name: '2026년 7월 14일 새 할 일' })).toHaveFocus());
});

it('keeps completed and incomplete items visible without a sidebar view filter', async () => {
  items = items.map((item) => item.id === 'event-ds' ? { ...item, completed: true } : item);
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');

  expect(screen.queryByRole('button', { name: '남은 일정' })).not.toBeInTheDocument();
  expect(screen.getAllByText('3주차 퀴즈 제출').length).toBeGreaterThan(0);
  expect(screen.getAllByText('운영체제 강의').length).toBeGreaterThan(0);
});

it('navigates months, returns to today, and selects a counted date', async () => {
  items = Array.from({ length: 4 }, (_, index) =>
    personal(`todo-${index}`, `할 일 ${index + 1}`, `2026-07-15T0${index + 1}:00:00Z`));
  render(<DashboardPage />);
  expect(await screen.findByRole('heading', { name: '2026년 7월' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '2026년 7월 15일, 일정 4개' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '다음 달' }));
  expect(await screen.findByRole('heading', { name: '2026년 8월' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '오늘' }));
  expect(await screen.findByRole('heading', { name: '2026년 7월' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 15일, 일정 4개' }));
  expect(screen.getByRole('region', { name: '2026년 7월 15일 할 일' })).toHaveClass('selected-day');
});

it('shows a multi-day all-day item only on its Seoul start date', async () => {
  items = [{
    ...imported('event-retreat', '여름 집중 세미나', '2026-07-13T15:00:00Z', courses[0]),
    endsAt: '2026-07-16T15:00:00Z', allDay: true,
  }];

  render(<DashboardPage />);
  await screen.findAllByText('여름 집중 세미나');

  const week = screen.getByRole('region', { name: '주간 달력' });
  expect(within(week).getAllByText('여름 집중 세미나')).toHaveLength(1);
  ['15', '16', '17'].forEach((day) => {
    const dateColumn = screen.getByRole('region', { name: `2026년 7월 ${day}일 할 일` });
    expect(within(dateColumn).queryByText('여름 집중 세미나')).not.toBeInTheDocument();
  });
});

it('opens a seven-day weekly calendar and navigates weeks', async () => {
  render(<DashboardPage />);

  const week = screen.getByRole('region', { name: '주간 달력' });
  expect(within(week).getAllByRole('button', { name: /2026년 7월 \d+일 선택/ })).toHaveLength(7);
  expect(screen.getByRole('button', { name: '이전 주' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '다음 주' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '이번 주' })).toBeInTheDocument();
  expect(await within(week).findByRole('button', { name: '보강 공지 일정 열기' })).toBeInTheDocument();
  expect(within(week).getByRole('button', { name: '과제 안내 일정 열기' })).toBeInTheDocument();
  expect(within(week).queryByRole('button', { name: '자료구조 · 2개' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '이전 주' }));
  expect(screen.getByRole('button', { name: '2026년 7월 5일 선택' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '다음 주' }));
  fireEvent.click(screen.getByRole('button', { name: '다음 주' }));
  expect(screen.getByRole('button', { name: '2026년 7월 19일 선택' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '이번 주' }));
  expect(screen.getByRole('button', { name: '2026년 7월 12일 선택' })).toBeInTheDocument();
});

it('clears the selected date without scrolling when moving to another week', async () => {
  const scrollIntoView = vi.fn();
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', {
    configurable: true, writable: true, value: scrollIntoView,
  });
  render(<DashboardPage />);

  fireEvent.click(await screen.findByRole('button', { name: '2026년 7월 16일 선택' }));
  expect(screen.getByRole('region', { name: '2026년 7월 16일 할 일' })).toHaveClass('selected-day');
  scrollIntoView.mockClear();

  fireEvent.click(screen.getByRole('button', { name: '다음 주' }));

  expect(screen.getByRole('button', { name: '2026년 7월 19일 선택' })).toBeInTheDocument();
  expect(document.querySelector('.week-day.selected-day')).toBeNull();
  expect(within(screen.getByRole('navigation', { name: '이번 주 날짜' }))
    .getAllByRole('button').every((button) => button.getAttribute('aria-pressed') === 'false')).toBe(true);
  expect(scrollIntoView).not.toHaveBeenCalled();
});

it('requests weekly items from Seoul midnight boundaries', async () => {
  vi.setSystemTime(new Date('2026-07-11T16:00:00Z'));
  render(<DashboardPage />);

  await waitFor(() => {
    const request = requests.filter((candidate) => new URL(candidate.url).pathname === '/api/calendar-items').at(-1)!;
    const query = new URL(request.url).searchParams;
    expect(query.get('from')).toBe('2026-07-11T15:00:00.000Z');
    expect(query.get('to')).toBe('2026-07-18T15:00:00.000Z');
  });
  expect(screen.getByRole('button', { name: '2026년 7월 12일 선택' })).toBeInTheDocument();
});

it('shows a range item once in week with course metadata on the compact card', async () => {
  items = [{
    ...imported('event-retreat', '여름 집중 세미나', '2026-07-13T15:00:00Z', courses[0]),
    endsAt: '2026-07-16T15:00:00Z', allDay: true,
  }];

  render(<DashboardPage />);
  const week = screen.getByRole('region', { name: '주간 달력' });
  expect(await within(week).findAllByRole('button', { name: '여름 집중 세미나 일정 열기' })).toHaveLength(1);

  const dateColumn = within(week).getByRole('button', { name: '2026년 7월 14일 선택' }).closest('article')!;
  fireEvent.click(within(dateColumn).getByRole('button', { name: '여름 집중 세미나 일정 열기' }));
  expect(screen.getByRole('dialog', { name: '주간 일정 편집' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '가져온 일정 상세' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '확인' }));
  expect(screen.queryByRole('dialog', { name: '주간 일정 편집' })).not.toBeInTheDocument();
  expect(within(dateColumn).getByText('여름 집중 세미나')).toBeInTheDocument();
  expect(within(dateColumn).getByText('자료구조')).toBeInTheDocument();
});

it('updates a course color from the shared user palette', async () => {
  render(<DashboardPage />);
  fireEvent.click((await screen.findAllByText('3주차 퀴즈 제출'))[0]);
  fireEvent.click(screen.getByRole('button', { name: '기본 색상 2 색상 선택 열기' }));
  const color = screen.getByRole('option', { name: '기본 색상 1 색상 선택' });
  fireEvent.click(color);

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/courses/course-ds' && request.method === 'PATCH')).toBe(true));
  expect(screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' })).toBeInTheDocument();
});

it('adds a custom color to the signed-in user palette and reuses it in the todo editor', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 14일 새 할 일' }));
  fireEvent.click(screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' }));
  fireEvent.click(screen.getByRole('button', { name: '색상 추가하기' }));
  fireEvent.change(screen.getByLabelText('색상 이름'), { target: { value: '운영체제' } });
  fireEvent.change(document.querySelector('input[type="color"]')!, { target: { value: '#654321' } });
  fireEvent.click(screen.getByRole('button', { name: '추가 완료' }));

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/todo-colors' && request.method === 'POST')).toBe(true));
  expect(await screen.findByRole('option', { name: '운영체제 색상 선택' })).toBeInTheDocument();
});

it('keeps imported source fields read-only and closes with confirmation', async () => {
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
  expect(screen.queryByLabelText('메모')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '확인' }));
  expect(screen.queryByRole('dialog', { name: '주간 일정 편집' })).not.toBeInTheDocument();
});

it('creates, edits, and deletes a personal todo', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 14일 새 할 일' }));
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '책 반납' } });
  fireEvent.change(screen.getByLabelText('부가 설명 또는 과목명'), { target: { value: '자료구조' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));
  expect(await screen.findByRole('button', { name: '책 반납 일정 열기' })).toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: '할 일 편집' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '책 반납 할 일 열기' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '책 반납 일정 열기' }));
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '도서관 책 반납' } });
  fireEvent.click(screen.getByRole('button', { name: '저장' }));
  expect(await screen.findByRole('button', { name: '도서관 책 반납 일정 열기' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '도서관 책 반납 일정 열기' }));
  expect(await screen.findByRole('heading', { name: '할 일 편집' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '삭제' }));
  fireEvent.click(within(screen.getByRole('dialog', { name: '할 일 삭제 확인' }))
    .getByRole('button', { name: '삭제' }));
  await waitFor(() => expect(screen.queryByRole('button', { name: '도서관 책 반납 일정 열기' })).not.toBeInTheDocument());
});

it('creates a fully detailed todo from the library action in a centered dialog', async () => {
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '보관함 0' }));
  fireEvent.click(screen.getByRole('button', { name: '보관함 Todo 추가하기' }));

  const dialog = screen.getByRole('dialog', { name: '보관함 새 할 일' });
  fireEvent.change(within(dialog).getByLabelText('할 일 제목'), { target: { value: '읽을 논문' } });
  fireEvent.change(within(dialog).getByLabelText('부가 설명 또는 과목명'), { target: { value: '운영체제' } });
  fireEvent.change(within(dialog).getByLabelText('종료 날짜'), { target: { value: '2026-07-18' } });
  fireEvent.click(within(dialog).getByRole('button', { name: '할 일 저장' }));

  expect(await screen.findByRole('button', { name: '읽을 논문 할 일 열기' })).toBeInTheDocument();
  expect(screen.queryByRole('dialog', { name: '보관함 새 할 일' })).not.toBeInTheDocument();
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
  const day = screen.getByRole('region', { name: '2026년 7월 14일 할 일' });
  const cardOrder = () => Array.from(day.querySelectorAll('.today-item'))
    .map((card) => card.getAttribute('aria-label'));
  expect(cardOrder()).toEqual(['먼저 둔 일 일정', '나중에 둔 일 일정']);

  fireEvent.click(screen.getByRole('checkbox', { name: '먼저 둔 일 완료' }));
  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/todos/todo-first' && request.method === 'PATCH')).toBe(true));
  expect(cardOrder()).toEqual(['먼저 둔 일 일정', '나중에 둔 일 일정']);
});

it('does not offer deletion for an imported event context menu', async () => {
  render(<DashboardPage />);
  const importedCard = await screen.findByRole('button', { name: '운영체제 강의 일정 열기' });
  fireEvent.contextMenu(importedCard, { clientX: 20, clientY: 30 });
  expect(screen.queryByRole('menuitem', { name: '삭제' })).not.toBeInTheDocument();
  expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/events/event-os'
    && request.method === 'DELETE')).toBe(false);
});

it('moves a sidebar todo onto a month date and persists native day ordering for todos and imported events', async () => {
  items = [
    personal('todo-first', '첫 번째', '2026-07-14T01:00:00Z', { displayOrder: 0 }),
    { ...imported('event-second', '두 번째', '2026-07-14T02:00:00Z', courses[0]), displayOrder: 1 },
  ];
  todoLibrary = items.filter((item) => item.type === 'PERSONAL_TODO');
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '보관함 1' }));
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
      scheduledDate: '2026-07-18',
    }));
  });
});

it('appends a weekly card to the end of another day without reordering that day', async () => {
  render(<DashboardPage />);
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue(''),
    effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart(await screen.findByRole('listitem', { name: '운영체제 강의 일정' }), { dataTransfer });
  const targetSurface = screen.getByLabelText('2026-07-15 Todo 놓기');
  fireEvent.dragOver(targetSurface, { dataTransfer });
  fireEvent.drop(targetSurface, { dataTransfer });

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/calendar-items/IMPORTED_EVENT/event-os/placement'
    && request.method === 'PATCH')).toBe(true));
  const placement = requests.find((request) =>
    new URL(request.url).pathname === '/api/calendar-items/IMPORTED_EVENT/event-os/placement')!;
  await expect(placement.clone().json()).resolves.toEqual({
    scheduledDate: '2026-07-15', displayOrder: 4,
  });
  expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/calendar-items/reorder'
    && request.method === 'POST')).toBe(false);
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
    scheduledDate: null, displayOrder: 0,
  });
  fireEvent.click(screen.getByRole('button', { name: '보관함 1' }));
  expect(await screen.findByRole('button', { name: '운영체제 강의 할 일 열기' })).toBeInTheDocument();
});

it('loads the full todo library independently from the visible calendar range', async () => {
  todoLibrary = [personal('todo-future', '먼 훗날 할 일', '2035-01-01T00:00:00Z')];
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '보관함 1' }));
  expect(await screen.findByRole('button', { name: '먼 훗날 할 일 할 일 열기' })).toBeInTheDocument();
  expect(requests.some((request) => new URL(request.url).pathname === '/api/calendar-items/library')).toBe(true);
});

it('asks for a date before restoring an archived Todo', async () => {
  todoLibrary = [personal('todo-archived', '보관한 과제', '2026-07-10T00:00:00Z', {
    scheduledDate: null, inLibrary: true, userModified: true,
  })];
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '보관함 1' }));
  fireEvent.contextMenu(await screen.findByRole('listitem', { name: '보관한 과제' }),
    { clientX: 20, clientY: 30 });
  fireEvent.click(screen.getByRole('menuitem', { name: '보관 해제' }));

  const dialog = screen.getByRole('dialog', { name: '보관 해제 날짜 선택' });
  fireEvent.change(within(dialog).getByLabelText('배치 날짜'), { target: { value: '2026-07-16' } });
  fireEvent.click(within(dialog).getByRole('button', { name: '이 날짜로 이동' }));

  await waitFor(() => expect(requests.some((request) =>
    new URL(request.url).pathname === '/api/calendar-items/PERSONAL_TODO/todo-archived/placement'
    && request.method === 'PATCH')).toBe(true));
  const restoreRequest = requests.find((request) =>
    new URL(request.url).pathname === '/api/calendar-items/PERSONAL_TODO/todo-archived/placement')!;
  await expect(restoreRequest.clone().json()).resolves.toEqual({ scheduledDate: '2026-07-16', displayOrder: 0 });
  await waitFor(() => expect(screen.queryByRole('dialog', { name: '보관 해제 날짜 선택' })).not.toBeInTheDocument());
});

it('keeps the saved library order after dropping one archived Todo after another', async () => {
  todoLibrary = [
    personal('todo-first', '보관 첫 번째', '2035-01-01T00:00:00Z', {
      displayOrder: 0, scheduledDate: null, inLibrary: true,
    }),
    personal('todo-second', '보관 두 번째', '2035-01-02T00:00:00Z', {
      displayOrder: 1, scheduledDate: null, inLibrary: true,
    }),
  ];
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '보관함 2' }));

  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart(await screen.findByRole('listitem', { name: '보관 첫 번째' }), { dataTransfer });
  const target = screen.getByRole('listitem', { name: '보관 두 번째' });
  fireEvent.dragOver(target, { dataTransfer });
  fireEvent.drop(target, { dataTransfer });

  await waitFor(() => expect(libraryCardTitles()).toEqual(['보관 두 번째', '보관 첫 번째']));
  const reorder = requests.find((request) =>
    new URL(request.url).pathname === '/api/calendar-items/library/reorder')!;
  await expect(reorder.clone().json()).resolves.toEqual({
    items: [
      { type: 'PERSONAL_TODO', id: 'todo-second', displayOrder: 0 },
      { type: 'PERSONAL_TODO', id: 'todo-first', displayOrder: 1 },
    ],
  });
});

it('shows a calendar item in the library immediately after dropping it among archived Todos', async () => {
  todoLibrary = [personal('todo-archived', '기존 보관 일정', '2035-01-01T00:00:00Z', {
    displayOrder: 0, scheduledDate: null, inLibrary: true,
  })];
  render(<DashboardPage />);
  fireEvent.click(await screen.findByRole('button', { name: '보관함 1' }));

  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart(await screen.findByRole('listitem', { name: '운영체제 강의 일정' }), { dataTransfer });
  const target = screen.getByRole('listitem', { name: '기존 보관 일정' });
  fireEvent.dragOver(target, { dataTransfer });
  fireEvent.drop(target, { dataTransfer });

  expect(await screen.findByRole('button', { name: '운영체제 강의 할 일 열기' })).toBeInTheDocument();
  expect(libraryCardTitles()).toContain('운영체제 강의');
});

it('shows a calendar item immediately when dropping it onto the empty root library surface', async () => {
  render(<DashboardPage />);

  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart(await screen.findByRole('listitem', { name: '운영체제 강의 일정' }), { dataTransfer });
  fireEvent.drop(screen.getByRole('button', { name: '보관함 0' }), { dataTransfer });

  fireEvent.click(await screen.findByRole('button', { name: '보관함 1' }));
  expect(await screen.findByRole('button', { name: '운영체제 강의 할 일 열기' })).toBeInTheDocument();
  expect(libraryCardTitles()).toEqual(['운영체제 강의']);
});

it('rolls an optimistic completion back when the API fails', async () => {
  failCompletion = true;
  render(<DashboardPage />);
  await screen.findAllByText('운영체제 강의');
  const checkbox = screen.getByLabelText('운영체제 강의 완료');
  fireEvent.click(checkbox);

  expect(await screen.findByRole('alert')).toHaveTextContent('완료 상태를 저장하지 못했습니다.');
  expect(checkbox).not.toBeChecked();
  expect(screen.getByText('· 0개 완료')).toBeInTheDocument();
});

it('shows an empty date without persisting a todo draft after session expiry', async () => {
  render(<DashboardPage />);
  await screen.findAllByText('3주차 퀴즈 제출');
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 16일, 일정 없음' }));
  expect(within(screen.getByRole('region', { name: '2026년 7월 16일 할 일' }))
    .getByText('일정이 없습니다.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 16일 새 할 일' }));
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '로그인 뒤 이어쓰기' } });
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
  if (pathname === '/api/courses/todo-progress' && request.method === 'GET') return json([]);
  if (pathname === '/api/calendar-imports' && request.method === 'POST') {
    return json({ created: 1, updated: 0, archived: 0, restored: 0, skipped: 0, skippedEvents: [] });
  }
  if (pathname === '/api/courses' && request.method === 'GET') return json(courses);
  if (pathname === '/api/todo-colors' && request.method === 'GET') return json(palette);
  if (pathname === '/api/todo-colors' && request.method === 'POST') {
    const body = await request.json() as { label: string; color: string };
    const created = { id: `custom-${palette.length}`, label: body.label, color: body.color, displayOrder: palette.length };
    palette = [...palette, created];
    return json(created, 201);
  }
  if (/^\/api\/todo-colors\/[^/]+$/.test(pathname) && request.method === 'PATCH') {
    const id = pathname.split('/').at(-1)!;
    const body = await request.json() as { label: string; color: string };
    palette = palette.map((entry) => entry.id === id ? { ...entry, ...body } : entry);
    return json(palette.find((entry) => entry.id === id));
  }
  if (pathname.startsWith('/api/todo-colors/') && request.method === 'DELETE') {
    const id = pathname.split('/').at(-1)!;
    palette = palette.filter((entry) => entry.id !== id);
    return new Response(null, { status: 204 });
  }
  if (pathname === '/api/recurring-schedules' && request.method === 'GET') return json([]);
  if (pathname === '/api/calendar-items/library' && request.method === 'GET') return json(todoLibrary);
  if (pathname === '/api/calendar-items/library/reorder' && request.method === 'POST') {
    const body = await request.json() as {
      items: Array<{ type: CalendarItem['type']; id: string; displayOrder: number }>;
    };
    const available = [...items, ...todoLibrary];
    const ordered = body.items.map((entry) => {
      const source = available.find((item) => item.type === entry.type && item.id === entry.id)!;
      return {
        ...source,
        scheduledDate: null,
        inLibrary: true,
        userModified: true,
        displayOrder: entry.displayOrder,
      };
    });
    const orderedKeys = new Set(ordered.map((item) => `${item.type}:${item.id}`));
    todoLibrary = [
      ...todoLibrary.filter((item) => !orderedKeys.has(`${item.type}:${item.id}`)),
      ...ordered,
    ];
    items = items.filter((item) => !orderedKeys.has(`${item.type}:${item.id}`));
    return json(todoLibrary);
  }
  if (pathname === '/api/calendar-items') return json(items);
  if (pathname.startsWith('/api/calendar-items/') && pathname.endsWith('/placement')
      && request.method === 'PATCH') {
    const [, , , type, id] = pathname.split('/');
    const placement = await request.json() as {
      scheduledDate: string | null; displayOrder: number;
    };
    const source = [...items, ...todoLibrary].find((item) => item.type === type && item.id === id)!;
    const updated: CalendarItem = {
      ...source, scheduledDate: placement.scheduledDate, inLibrary: placement.scheduledDate === null,
      userModified: true, displayOrder: placement.displayOrder,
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
    const body = await request.json() as { title: string; subject: string | null; dueAt: string; endsAt: string | null; allDay: boolean;
      color: string; important: boolean };
    const created: CalendarItem = {
      type: 'PERSONAL_TODO', id: 'todo-new', title: body.title,
      startsAt: body.allDay ? `${body.dueAt}T00:00:00Z` : body.dueAt, endsAt: body.endsAt, allDay: body.allDay,
      completed: false, completedAt: null, color: body.color, courseId: null, courseName: body.subject ?? '미분류•기타',
      important: body.important, displayOrder: 0,
      displayOrderByDate: {},
    };
    items = [...items, created];
    return json(created, 201);
  }
  if (pathname === '/api/todos/library' && request.method === 'POST') {
    const body = await request.json() as { title: string; subject: string | null; dueAt: string;
      endsAt: string | null; allDay: boolean; color: string; important: boolean };
    const created: CalendarItem = {
      type: 'PERSONAL_TODO', id: 'todo-library-new', title: body.title,
      startsAt: body.allDay ? `${body.dueAt}T00:00:00Z` : body.dueAt, endsAt: body.endsAt,
      allDay: body.allDay, completed: false, completedAt: null, color: body.color,
      courseId: null, courseName: body.subject ?? '미분류•기타', important: body.important,
      displayOrder: 0, displayOrderByDate: {},
      scheduledDate: null, inLibrary: true, userModified: true,
    };
    todoLibrary = [...todoLibrary, created];
    return json(created, 201);
  }
  if (pathname.startsWith('/api/todos/') && request.method === 'PATCH') {
    const id = pathname.split('/').at(-1)!;
    const patch = await request.json() as Partial<CalendarItem> & { dueAt?: string };
    items = items.map((item) => item.id === id ? { ...item, ...patch,
      startsAt: patch.dueAt ?? item.startsAt } : item);
    todoLibrary = todoLibrary.map((item) => item.id === id ? { ...item, ...patch,
      startsAt: patch.dueAt ?? item.startsAt } : item);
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
    completed: false, completedAt: null, color: course.color,
    courseId: course.id, courseName: course.name, important: false,
    displayOrder: 0, displayOrderByDate: {} };
}

function personal(id: string, title: string, startsAt: string, overrides: Partial<CalendarItem> = {}): CalendarItem {
  return { type: 'PERSONAL_TODO', id, title, startsAt, endsAt: null, allDay: false,
    completed: false, completedAt: null, color: '#7B2336',
    courseId: null, courseName: null, important: false,
    displayOrder: 0, displayOrderByDate: {}, ...overrides };
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function jsonError(status: number) {
  return json({ code: 'REQUEST_FAILED', message: 'failed', fieldErrors: {}, traceId: 'trace-dashboard' }, status);
}

function libraryCardTitles() {
  return Array.from(document.querySelectorAll<HTMLElement>('[data-library-card="true"]'))
    .map((card) => card.getAttribute('aria-label'));
}
