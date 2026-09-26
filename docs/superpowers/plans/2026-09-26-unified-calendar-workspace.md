# Unified Calendar Workspace Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 월간·주간 탭을 하나의 캘린더 작업공간으로 합치고, 미니 월간 달력에서 선택한 날짜가 오른쪽 요일별 세로 목록의 해당 주와 위치로 연결되게 한다.

**Architecture:** 캘린더 보기 상태를 `calendar | placement`로 축소한다. `MiniCalendar`는 월 탐색과 날짜별 개수만 담당하고, `WeekBoard`는 Todo를 조작하는 주 콘텐츠를 담당한다. `DashboardPage`가 두 컴포넌트의 `selectedDate`, `weekStart`, 스크롤 요청을 조정하며 월 범위와 주 범위를 각각 가져와 중복 없이 합친다.

**Tech Stack:** React 19, TypeScript, Vite, Vitest, Testing Library, CSS

**Spec:** `docs/superpowers/specs/2026-09-26-unified-calendar-workspace-design.md`

## Global Constraints

- 상단 전환 항목은 정확히 `캘린더`, `시간 배치` 두 개다.
- 주간 콘텐츠는 일요일부터 토요일까지 요일별 세로 목록을 사용한다.
- 주간 Todo 카드에는 제목과 D-day만 표시하고 과목명은 표시하지 않는다.
- 미니 달력은 Todo 제목을 표시하지 않고 날짜별 개수만 표시한다.
- 미니 달력 날짜 선택은 해당 주를 열고 해당 요일로 스크롤·강조한다.
- Todo 생성·완료·드래그 이동·정렬·미배치 이동·반복 일정 동작을 유지한다.
- 백엔드 API와 데이터베이스는 변경하지 않는다.
- `prefers-reduced-motion: reduce`에서는 부드러운 스크롤을 사용하지 않는다.

## Review Focus

- 미니 달력에서 현재 주와 다른 달의 날짜를 선택해도 새 주가 렌더링된 다음 정확한 요일로 이동해야 한다.
- 미니 달력 월만 이동하고 날짜를 선택하지 않은 경우 오른쪽 주간 목록은 기존 선택 주를 유지해야 한다.
- 월 범위와 주 범위가 겹칠 때 동일한 일정이 두 번 렌더링되지 않아야 한다.
- 브라우저가 `matchMedia` 또는 `scrollIntoView`를 제공하지 않아도 캘린더가 오류 없이 렌더링되어야 한다.
- 모바일에서 미니 달력 패널을 닫은 뒤에도 선택 날짜와 주간 강조 상태가 유지되어야 한다.

---

### Task 1: 캘린더 보기 상태 단순화

**Files:**
- Modify: `frontend/src/dashboard/CalendarModeTabs.tsx`
- Modify: `frontend/src/dashboard/CalendarModeTabs.test.tsx`
- Modify: `frontend/src/shell/AppShell.tsx`
- Modify: `frontend/src/shell/AppShell.test.tsx`
- Modify: `frontend/src/dashboard/CalendarWorkspaceHeader.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/scheduler/SchedulerPage.tsx`

**Interfaces:**
- Produces: `CalendarMode = 'calendar' | 'placement'`
- Produces: `CalendarModeTabsProps.onChange(mode: CalendarMode): void`
- Consumes: 기존 `weekStart`와 `onWeekStartChange` 상태는 `DashboardPage`와 `SchedulerPage`가 계속 공유한다.

- [ ] **Step 1: 두 개의 보기만 노출하는 실패 테스트 작성**

```tsx
it('offers one calendar workspace and one time placement workspace', () => {
  const onChange = vi.fn();
  render(<CalendarModeTabs value="calendar" onChange={onChange} />);

  expect(screen.getByRole('button', { name: '캘린더' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByRole('button', { name: '시간 배치' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '월간 달력' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '주간 달력' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '시간 배치' }));
  expect(onChange).toHaveBeenCalledWith('placement');
});
```

- [ ] **Step 2: 실패 확인**

Run: `cd frontend && npm test -- --run src/dashboard/CalendarModeTabs.test.tsx src/shell/AppShell.test.tsx`

Expected: 기존 `month | week | placement` 타입과 세 버튼 때문에 FAIL.

- [ ] **Step 3: 보기 상태와 셸 분기 구현**

```tsx
export type CalendarMode = 'calendar' | 'placement';

const MODES: Array<{ value: CalendarMode; label: string }> = [
  { value: 'calendar', label: '캘린더' },
  { value: 'placement', label: '시간 배치' },
];
```

`AppShell`의 초기 모드를 `calendar`로 바꾸고 `placement`일 때만 `SchedulerPage`, 그 외에는 `DashboardPage`를 렌더링한다. `SchedulerPage`에서 `CalendarWorkspaceHeader`에 전달하는 타입도 새 계약을 사용한다.

이 태스크가 독립적으로 컴파일되도록 `DashboardPage`는 기존 내부 `month | week` 렌더링 상태를 임시로 유지하되 외부 `mode` prop을 제거하고 헤더에는 항상 `mode="calendar"`를 전달한다. `changeCalendarMode('placement')`만 `AppShell`로 전달하고 기존 `주간 확대` 동작은 내부 상태만 `week`로 바꾼다. Task 3에서 이 임시 내부 분기를 완전히 제거한다.

- [ ] **Step 4: 관련 테스트 통과 확인**

Run: `cd frontend && npm test -- --run src/dashboard/CalendarModeTabs.test.tsx src/shell/AppShell.test.tsx src/scheduler/SchedulerPage.test.tsx`

Expected: 모든 테스트 PASS.

- [ ] **Step 5: 커밋**

```bash
git add frontend/src/dashboard/CalendarModeTabs.tsx frontend/src/dashboard/CalendarModeTabs.test.tsx frontend/src/dashboard/CalendarWorkspaceHeader.tsx frontend/src/dashboard/DashboardPage.tsx frontend/src/dashboard/DashboardPage.test.tsx frontend/src/shell/AppShell.tsx frontend/src/shell/AppShell.test.tsx frontend/src/scheduler/SchedulerPage.tsx frontend/src/scheduler/SchedulerPage.test.tsx
git commit -m "refactor: 캘린더 보기 상태 통합"
```

### Task 2: 날짜 탐색 전용 미니 달력 추가

**Files:**
- Create: `frontend/src/dashboard/MiniCalendar.tsx`
- Create: `frontend/src/dashboard/MiniCalendar.test.tsx`
- Create: `frontend/src/dashboard/calendarDates.ts`
- Modify: `frontend/src/dashboard/CalendarBoard.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/WeekBoard.tsx`
- Modify: `frontend/src/dashboard/DayTodoList.tsx`
- Modify: `frontend/src/dashboard/ItemDetail.tsx`
- Modify: `frontend/src/dashboard/TodoLibrary.tsx`
- Modify: `frontend/src/dashboard/deadline.ts`
- Modify: `frontend/src/scheduler/SchedulerPage.tsx`
- Modify: `frontend/src/scheduler/WeeklyScheduler.tsx`

**Interfaces:**
- Produces: `monthCells(month: Date): Date[]` from `calendarDates.ts`
- Produces: `miniCalendarRange(month: Date): { from: string; to: string }`, where `to` is exclusive.
- Produces: `MiniCalendarProps.onSelectDate(date: string): void`
- Consumes: `CalendarItem[]`, `selectedDate`, 현재 표시 `month`.

- [ ] **Step 1: 미니 달력 동작 실패 테스트 작성**

```tsx
it('shows counts without Todo titles and selects an adjacent-month date', () => {
  const onSelectDate = vi.fn();
  render(<MiniCalendar month={new Date(2026, 8, 1)} selectedDate="2026-09-22"
    items={[todo({ id: 'one', title: '긴 과제 제목', startsAt: '2026-09-22T00:00:00+09:00' })]}
    onPrevious={vi.fn()} onNext={vi.fn()} onToday={vi.fn()} onSelectDate={onSelectDate} />);

  expect(screen.getByRole('grid', { name: '2026년 9월 미니 달력' })).toBeInTheDocument();
  expect(screen.queryByText('긴 과제 제목')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '2026년 9월 22일, 일정 1개' }))
    .toHaveAttribute('aria-pressed', 'true');

  fireEvent.click(screen.getByRole('button', { name: '2026년 10월 1일, 일정 없음' }));
  expect(onSelectDate).toHaveBeenCalledWith('2026-10-01');
});

it('returns a grid-aligned exclusive fetch range', () => {
  expect(miniCalendarRange(new Date(2026, 8, 1))).toEqual({
    from: '2026-08-30',
    to: '2026-10-04',
  });
});
```

- [ ] **Step 2: 실패 확인**

Run: `cd frontend && npm test -- --run src/dashboard/MiniCalendar.test.tsx`

Expected: `MiniCalendar`과 `calendarDates`가 없어 FAIL.

- [ ] **Step 3: 날짜 유틸리티와 미니 달력 구현**

```tsx
export function miniCalendarRange(month: Date) {
  const cells = monthCells(month);
  return {
    from: localDateKey(cells[0]),
    to: addDaysToDateKey(localDateKey(cells[cells.length - 1]), 1),
  };
}

export function MiniCalendar(props: MiniCalendarProps) {
  const cells = monthCells(props.month);
  return <section className="mini-calendar" aria-label="날짜 탐색">
    <header className="mini-calendar-header">
      <button type="button" aria-label="이전 달" onClick={props.onPrevious}>‹</button>
      <h2>{props.month.getFullYear()}년 {props.month.getMonth() + 1}월</h2>
      <button type="button" aria-label="다음 달" onClick={props.onNext}>›</button>
      <button type="button" onClick={props.onToday}>오늘</button>
    </header>
    <div role="grid" aria-label={`${props.month.getFullYear()}년 ${props.month.getMonth() + 1}월 미니 달력`}>
      {cells.map((date) => {
        const key = localDateKey(date);
        const count = itemsForDate(props.items, key).length;
        return <button key={key} type="button" role="gridcell"
          aria-label={`${date.getFullYear()}년 ${date.getMonth() + 1}월 ${date.getDate()}일, ${count ? `일정 ${count}개` : '일정 없음'}`}
          aria-pressed={key === props.selectedDate}
          onClick={() => props.onSelectDate(key)}>
          <span>{date.getDate()}</span>{count > 0 && <small>{count}</small>}
        </button>;
      })}
    </div>
  </section>;
}
```

날짜·주 계산 함수는 `calendarDates.ts`로 옮기고 기존 import를 새 파일로 변경한다. 이 단계에서는 `CalendarBoard` 렌더러를 남겨 기존 테스트가 계속 컴파일되게 한다.

- [ ] **Step 4: 미니 달력과 기존 날짜 소비자 테스트 통과 확인**

Run: `cd frontend && npm test -- --run src/dashboard/MiniCalendar.test.tsx src/dashboard/CalendarRefresh.test.tsx src/dashboard/CalendarDrag.test.tsx src/scheduler/WeeklyScheduler.test.tsx`

Expected: 모든 테스트 PASS.

- [ ] **Step 5: 커밋**

```bash
git add frontend/src/dashboard/MiniCalendar.tsx frontend/src/dashboard/MiniCalendar.test.tsx frontend/src/dashboard/calendarDates.ts frontend/src/dashboard/CalendarBoard.tsx frontend/src/dashboard/DashboardPage.tsx frontend/src/dashboard/WeekBoard.tsx frontend/src/dashboard/DayTodoList.tsx frontend/src/dashboard/ItemDetail.tsx frontend/src/dashboard/TodoLibrary.tsx frontend/src/dashboard/deadline.ts frontend/src/scheduler/SchedulerPage.tsx frontend/src/scheduler/WeeklyScheduler.tsx
git commit -m "feat: 날짜 탐색용 미니 달력 추가"
```

### Task 3: 미니 달력과 주간 목록 통합

**Files:**
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/dashboard/WeekBoard.tsx`
- Modify: `frontend/src/dashboard/CalendarWorkspaceHeader.tsx`

**Interfaces:**
- Produces: `AgendaScrollRequest = { date: string; requestId: number; focus: boolean }`
- Produces: `WeekBoardProps.scrollRequest?: AgendaScrollRequest`
- Produces: `mergeCalendarItems(ranges: CalendarItem[][]): CalendarItem[]`
- Consumes: `miniCalendarRange(month)`, `startOfWeekKey(date)`, `weekStart`, `selectedDate`.

- [ ] **Step 1: 통합 화면과 외부 날짜 이동 실패 테스트 작성**

```tsx
it('renders a mini month navigator beside the weekly agenda', async () => {
  render(<DashboardPage mode="calendar" />);

  expect(await screen.findByRole('region', { name: '주간 달력' })).toBeInTheDocument();
  expect(screen.getByLabelText('날짜 탐색')).toBeInTheDocument();
  expect(screen.queryByRole('region', { name: '월간 달력' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '날짜 상세 접기' })).not.toBeInTheDocument();
});

it('opens a different month week and scrolls to a date chosen in the mini calendar', async () => {
  const scrollIntoView = vi.fn();
  HTMLElement.prototype.scrollIntoView = scrollIntoView;
  render(<DashboardPage mode="calendar" />);

  fireEvent.click(await screen.findByRole('button', { name: '다음 달' }));
  fireEvent.click(await screen.findByRole('button', { name: '2026년 8월 3일, 일정 없음' }));

  await waitFor(() => expect(screen.getByRole('region', { name: '2026년 8월 3일 할 일' }))
    .toHaveClass('selected-day'));
  expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth', block: 'start' });
});

it('keeps the current agenda week when only the mini calendar month changes', async () => {
  render(<DashboardPage mode="calendar" />);
  expect(await screen.findByRole('region', { name: '2026년 7월 14일 할 일' })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '다음 달' }));

  expect(screen.getByRole('region', { name: '2026년 7월 14일 할 일' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '2026년 8월' })).toBeInTheDocument();
});

it('deduplicates overlapping month and week responses', () => {
  const shared = imported('event-1', '중복 일정', '2026-07-14T01:00:00Z', courses[0]);
  expect(mergeCalendarItems([[shared], [shared]])).toEqual([shared]);
});

it('still selects a date when optional scrolling browser APIs are unavailable', async () => {
  vi.stubGlobal('matchMedia', undefined);
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: undefined });
  render(<DashboardPage mode="calendar" />);

  fireEvent.click(await screen.findByRole('button', { name: '2026년 7월 21일, 일정 없음' }));

  expect(screen.getByRole('region', { name: '2026년 7월 21일 할 일' })).toHaveClass('selected-day');
});
```

- [ ] **Step 2: 실패 확인**

Run: `cd frontend && npm test -- --run src/dashboard/DashboardPage.test.tsx`

Expected: 통합 레이아웃, 스크롤 요청, 응답 병합 함수가 없어 FAIL.

- [ ] **Step 3: 범위 조회와 선택 상태 통합 구현**

```tsx
function selectCalendarDate(date: string, focus = false) {
  setSelectedDate(date);
  setMonth(dateFromKey(`${date.slice(0, 7)}-01`));
  changeWeekStart(startOfWeekKey(date));
  setAgendaScrollRequest((current) => ({
    date,
    requestId: current.requestId + 1,
    focus,
  }));
}

export function mergeCalendarItems(ranges: CalendarItem[][]) {
  const merged = new Map<string, CalendarItem>();
  ranges.flat().forEach((item) => merged.set(`${item.type}:${item.id}`, item));
  return [...merged.values()];
}
```

캘린더 데이터 effect는 `miniCalendarRange(month)`와 `{ from: weekStart, to: addDaysToDateKey(weekStart, 7) }`를 각각 캐시·조회하고 `mergeCalendarItems`로 합친다. 월 이동은 `month`만 바꾸며 오른쪽 주는 유지한다. 날짜 선택은 주와 월을 함께 갱신한다.

`DashboardPage`는 항상 다음 구조를 렌더링한다.

```tsx
<div className="unified-calendar-workspace">
  <MiniCalendar month={month} items={items} selectedDate={selectedDate}
    onPrevious={showPreviousMonth} onNext={showNextMonth} onToday={selectToday}
    onSelectDate={(date) => selectCalendarDate(date, true)} />
  <WeekBoard weekStart={weekStart} items={items} selectedDate={selectedDate}
    scrollRequest={agendaScrollRequest} {...todoActions} />
</div>
```

기존 `TodayPanel`, 월간/주간 분기, `dayPanelOpen`, `compactCalendar`, 월간 날짜 상세 패널을 제거한다. Todo 선택과 생성은 기존 `WeeklyItemDialog`를 캘린더 화면 전체에서 사용한다.

- [ ] **Step 4: 외부 스크롤 요청과 접근성 구현**

```tsx
export interface AgendaScrollRequest {
  date: string;
  requestId: number;
  focus: boolean;
}

useEffect(() => {
  if (!props.scrollRequest) return;
  const target = document.getElementById(`agenda-${props.scrollRequest.date}`);
  if (!target) return;
  const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
  target.scrollIntoView?.({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' });
  if (props.scrollRequest.focus) {
    target.querySelector<HTMLElement>('.day-number')?.focus({ preventScroll: true });
  }
}, [props.scrollRequest?.requestId, props.scrollRequest?.date]);
```

`WeekBoard`의 선택 요일은 `aria-current="date"`와 `selected-day` 클래스를 함께 사용한다. `scrollIntoView`와 `matchMedia`는 선택적 호출로 처리한다.

- [ ] **Step 5: 중간 검증**

Run: `cd frontend && npm test -- --run src/dashboard/DashboardPage.test.tsx src/dashboard/CalendarRefresh.test.tsx src/dashboard/CalendarDrag.test.tsx src/shell/AppShell.test.tsx`

Expected: 모든 테스트 PASS.

- [ ] **Step 6: 커밋**

```bash
git add frontend/src/dashboard/DashboardPage.tsx frontend/src/dashboard/DashboardPage.test.tsx frontend/src/dashboard/WeekBoard.tsx frontend/src/dashboard/CalendarWorkspaceHeader.tsx
git commit -m "feat: 미니 달력과 주간 Todo 목록 통합"
```

### Task 4: 반응형 레이아웃과 월간 보드 정리

**Files:**
- Modify: `frontend/src/dashboard/calendar-refresh.css`
- Modify: `frontend/src/styles/app.css`
- Modify: `frontend/src/styles/app.test.ts`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/dashboard/CalendarDrag.test.tsx`
- Modify: `frontend/src/dashboard/CalendarRefresh.test.tsx`
- Delete: `frontend/src/dashboard/CalendarBoard.tsx`

**Interfaces:**
- Consumes: `.unified-calendar-workspace`, `.mini-calendar`, `.week-agenda` 클래스.
- Produces: 모바일 토글 `aria-expanded`, `aria-controls="mini-calendar-panel"`.

- [ ] **Step 1: 레이아웃과 모바일 패널 실패 테스트 작성**

```tsx
import calendarCss from '../dashboard/calendar-refresh.css?raw';

it('uses a two-column desktop workspace and a collapsible mobile mini calendar', () => {
  expect(calendarCss).toMatch(/\.unified-calendar-workspace\s*\{[^}]*grid-template-columns:\s*280px\s+minmax\(0,\s*1fr\)/s);
  expect(calendarCss).toMatch(/@media\s*\(max-width:\s*720px\)[\s\S]*\.unified-calendar-workspace\s*\{[^}]*grid-template-columns:\s*1fr/s);
});
```

```tsx
it('collapses the mini calendar on mobile after choosing a date', async () => {
  mockViewport(600);
  render(<DashboardPage mode="calendar" />);

  const toggle = screen.getByRole('button', { name: '미니 달력 열기' });
  fireEvent.click(toggle);
  fireEvent.click(screen.getByRole('button', { name: '2026년 7월 21일, 일정 없음' }));

  expect(toggle).toHaveAttribute('aria-expanded', 'false');
  expect(screen.getByRole('region', { name: '2026년 7월 21일 할 일' })).toHaveClass('selected-day');
});
```

- [ ] **Step 2: 실패 확인**

Run: `cd frontend && npm test -- --run src/dashboard/DashboardPage.test.tsx src/styles/app.test.ts`

Expected: 통합 그리드 스타일과 모바일 토글이 없어 FAIL.

- [ ] **Step 3: 데스크톱·모바일 스타일 구현**

```css
.unified-calendar-workspace {
  display: grid;
  grid-template-columns: 280px minmax(0, 1fr);
  align-items: start;
  gap: 24px;
  width: min(100%, 1280px);
  margin: 0 auto;
}

.mini-calendar {
  position: sticky;
  top: 82px;
  padding: 14px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: #fff;
}

.week-agenda .week-day.selected-day {
  background: #fbf4f6 !important;
  box-shadow: inset 3px 0 0 #9d5366 !important;
}

@media (max-width: 720px) {
  .unified-calendar-workspace { grid-template-columns: 1fr; gap: 12px; }
  .mini-calendar { position: static; }
  .mini-calendar[data-open='false'] { display: none; }
}
```

모바일에서만 `미니 달력 열기/접기` 버튼을 노출한다. 날짜 선택 후 `setMiniCalendarOpen(false)`를 호출한다. 데스크톱에서는 패널을 항상 렌더링한다.

- [ ] **Step 4: 사용하지 않는 월간 보드 제거**

`CalendarBoard`를 import하거나 렌더링하는 코드가 없는지 `rg -n "CalendarBoard" frontend/src`로 확인한다. 날짜 함수는 이미 `calendarDates.ts`로 이동했으므로 `CalendarBoard.tsx`와 월간 보드 전용 테스트 케이스를 삭제한다. `app.css`와 `calendar-refresh.css`의 `.calendar-board`, `.month-grid`, `.calendar-chip`, `.day-cell` 규칙을 제거한다.

- [ ] **Step 5: 전체 프론트엔드 검증**

Run: `cd frontend && npm test -- --run`

Expected: 모든 테스트 PASS.

Run: `cd frontend && npm run build`

Expected: TypeScript와 Vite 프로덕션 빌드 PASS.

- [ ] **Step 6: 브라우저 검증**

Run: `cd frontend && npm run dev -- --host 127.0.0.1 --port 5176`

확인 항목:

1. `캘린더`, `시간 배치` 탭의 위치가 두 화면에서 같다.
2. 미니 달력 날짜를 선택하면 오른쪽 주와 강조 위치가 바뀐다.
3. 미니 달력 월 이동만으로 오른쪽 주가 바뀌지 않는다.
4. 긴 Todo 제목과 D-day가 넓은 화면에서 한 줄로 보인다.
5. Todo 완료, 추가, 드래그 이동, 정렬, 미배치 패널이 동작한다.
6. 720px 이하에서 미니 달력 토글과 자동 접기가 동작한다.
7. 시간 배치 화면의 주 이동과 미배치 트레이가 유지된다.

- [ ] **Step 7: 커밋**

```bash
git add frontend/src/dashboard frontend/src/styles/app.css frontend/src/styles/app.test.ts
git commit -m "style: 통합 캘린더 반응형 레이아웃 개선"
```

### Task 5: 최종 회귀 검증과 브랜치 정리

**Files:**
- Modify only if verification exposes a defect in the files owned by Tasks 1–4.

**Interfaces:**
- Consumes: Tasks 1–4의 완성된 통합 캘린더.
- Produces: 검증된 브랜치와 브라우저 미리보기.

- [ ] **Step 1: 제거된 모드와 월간 보드 참조 확인**

Run: `rg -n "value:\s*'month'|value:\s*'week'|CalendarBoard|month-grid|calendar-chip" frontend/src frontend/e2e`

Expected: 제거된 보기 값과 전체 월간 보드 컴포넌트·스타일 참조 0건.

- [ ] **Step 2: 변경 범위 정적 검증**

Run: `git diff --check`

Expected: 출력 없이 exit 0.

- [ ] **Step 3: 전체 테스트와 빌드 재실행**

Run: `cd frontend && npm test -- --run`

Expected: 모든 테스트 PASS.

Run: `cd frontend && npm run build`

Expected: 빌드 PASS.

- [ ] **Step 4: 최종 브라우저 QA**

데스크톱 1280×720과 모바일 390×844에서 Task 4의 일곱 항목을 다시 확인한다. 선택 탭 배경은 `rgb(245, 236, 239)`이고 불투명해야 한다. 미니 달력은 데스크톱에서 260–300px 폭, 주간 목록은 나머지 폭을 사용해야 한다.

- [ ] **Step 5: 검증 중 수정이 있었다면 커밋**

```bash
git add frontend/src frontend/e2e
git commit -m "fix: 통합 캘린더 상호작용 보정"
```
