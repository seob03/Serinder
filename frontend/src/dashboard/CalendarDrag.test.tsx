import { createEvent, fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { CalendarBoard } from './CalendarBoard';
import { TodayPanel } from './TodayPanel';
import { WeekBoard } from './WeekBoard';

const item = (id: string, title: string): CalendarItem => ({
  type: 'PERSONAL_TODO', id, title, startsAt: '2026-07-14T00:00:00Z', endsAt: null,
  allDay: true, completed: false, completedAt: null, color: '#2563EB',
  courseId: null, courseName: null, important: false, folderId: null, folderName: null, displayOrder: 0,
  displayOrderByDate: { '2026-07-14': 0 },
});

it('accepts a sidebar todo on month and week date surfaces', () => {
  const onDropItem = vi.fn();
  const dataTransfer = { getData: vi.fn().mockReturnValue('PERSONAL_TODO:todo-1'), dropEffect: '' };
  const common = { items: [], selectedDate: '2026-07-14', onPrevious: vi.fn(), onNext: vi.fn(), onSelectDate: vi.fn(), onSelectItem: vi.fn(), onDropItem };
  const { unmount } = render(<CalendarBoard {...common} month={new Date(2026, 6, 1)} onToday={vi.fn()} onExpandWeek={vi.fn()} />);
  const monthCell = screen.getByLabelText('2026-07-18 Todo 놓기');
  fireEvent.dragOver(monthCell, { dataTransfer });
  fireEvent.drop(monthCell, { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:todo-1', '2026-07-18');
  unmount();

  render(<WeekBoard {...common} weekStart="2026-07-12" onThisWeek={vi.fn()} onShowMonth={vi.fn()}
    onToggle={vi.fn()} onCreate={vi.fn()} />);
  const weekDay = screen.getByLabelText('2026-07-18 Todo 놓기');
  fireEvent.drop(weekDay, { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:todo-1', '2026-07-18');
});

it('marks all month dates eligible during drag and emphasizes the hovered date', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:todo-1'),
    effectAllowed: '', dropEffect: '',
  };
  render(<CalendarBoard month={new Date(2026, 6, 1)} items={[item('todo-1', '일정')]}
    selectedDate="2026-07-14" onPrevious={vi.fn()} onNext={vi.fn()} onToday={vi.fn()}
    onExpandWeek={vi.fn()} onSelectDate={vi.fn()} onSelectItem={vi.fn()} />);

  fireEvent.dragStart(screen.getByRole('button', { name: '일정' }), { dataTransfer });
  const target = screen.getByLabelText('2026-07-18 Todo 놓기');
  expect(target).toHaveAttribute('data-drop-eligible', 'true');
  fireEvent.dragEnter(target, { dataTransfer });
  expect(target).toHaveAttribute('data-drop-hovered', 'true');
  expect(target).toHaveClass('is-drop-hovered');
  fireEvent.dragEnd(screen.getByRole('button', { name: '일정' }), { dataTransfer });
  expect(target).toHaveAttribute('data-drop-eligible', 'false');
  expect(target).toHaveAttribute('data-drop-hovered', 'false');
});

it('updates the month drop target on every adjacent drag-over event', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:todo-1'),
    types: ['application/x-serinder-item'], effectAllowed: '', dropEffect: '',
  };
  render(<CalendarBoard month={new Date(2026, 6, 1)} items={[]}
    selectedDate="2026-07-14" onPrevious={vi.fn()} onNext={vi.fn()} onToday={vi.fn()}
    onExpandWeek={vi.fn()} onSelectDate={vi.fn()} onSelectItem={vi.fn()} />);

  const first = screen.getByLabelText('2026-07-10 Todo 놓기');
  const adjacent = screen.getByLabelText('2026-07-09 Todo 놓기');
  fireEvent.dragEnter(first, { dataTransfer });
  expect(first).toHaveAttribute('data-drop-hovered', 'true');

  fireEvent.dragOver(adjacent, { dataTransfer });
  expect(first).toHaveAttribute('data-drop-hovered', 'false');
  expect(adjacent).toHaveAttribute('data-drop-hovered', 'true');
});

it('marks week columns eligible during drag and clears every indicator after drop', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:source'),
    effectAllowed: '', dropEffect: '',
  };
  render(<WeekBoard weekStart="2026-07-12" items={[item('source', '화요일 일정')]}
    selectedDate="2026-07-14" onPrevious={vi.fn()} onNext={vi.fn()} onThisWeek={vi.fn()}
    onShowMonth={vi.fn()} onSelectDate={vi.fn()} onSelectItem={vi.fn()} onToggle={vi.fn()}
    onCreate={vi.fn()} onDropItem={vi.fn()} />);

  const source = screen.getByRole('listitem', { name: '화요일 일정 일정' });
  fireEvent.dragStart(source, { dataTransfer });
  const saturday = screen.getByRole('region', { name: '2026년 7월 18일 할 일' });
  expect(saturday).toHaveAttribute('data-drop-eligible', 'true');
  fireEvent.dragEnter(saturday, { dataTransfer });
  expect(saturday).toHaveAttribute('data-drop-hovered', 'true');
  fireEvent.drop(screen.getByLabelText('2026-07-18 Todo 놓기'), { dataTransfer });
  expect(saturday).toHaveAttribute('data-drop-eligible', 'false');
  expect(saturday).toHaveAttribute('data-drop-hovered', 'false');
  expect(screen.queryByText('여기에 놓기')).not.toBeInTheDocument();
});

it('clears month and week destination styling even when the drop target stops propagation', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:external'),
    types: ['application/x-serinder-item'], effectAllowed: '', dropEffect: '',
  };
  const blocker = <div aria-label="보관함 드롭 구역"
    onDragOver={(event) => event.preventDefault()}
    onDrop={(event) => {
      event.preventDefault();
      event.stopPropagation();
    }} />;
  const monthProps = {
    month: new Date(2026, 6, 1), items: [], selectedDate: '2026-07-14',
    onPrevious: vi.fn(), onNext: vi.fn(), onToday: vi.fn(), onExpandWeek: vi.fn(),
    onSelectDate: vi.fn(), onSelectItem: vi.fn(),
  };
  const { unmount } = render(<><button draggable>외부 Todo</button>
    <CalendarBoard {...monthProps} />{blocker}</>);

  fireEvent.dragStart(screen.getByRole('button', { name: '외부 Todo' }), { dataTransfer });
  const monthDay = screen.getByLabelText('2026-07-14 Todo 놓기');
  fireEvent.dragEnter(monthDay, { dataTransfer });
  expect(monthDay).toHaveAttribute('data-drop-hovered', 'true');
  fireEvent.drop(screen.getByLabelText('보관함 드롭 구역'), { dataTransfer });
  expect(monthDay).toHaveAttribute('data-drop-eligible', 'false');
  expect(monthDay).toHaveAttribute('data-drop-hovered', 'false');
  unmount();

  render(<><button draggable>외부 Todo</button>
    <WeekBoard weekStart="2026-07-12" items={[]} selectedDate="2026-07-14"
      onPrevious={vi.fn()} onNext={vi.fn()} onThisWeek={vi.fn()} onShowMonth={vi.fn()}
      onSelectDate={vi.fn()} onSelectItem={vi.fn()} onToggle={vi.fn()} onCreate={vi.fn()} />
    {blocker}</>);
  fireEvent.dragStart(screen.getByRole('button', { name: '외부 Todo' }), { dataTransfer });
  const weekDay = screen.getByRole('region', { name: '2026년 7월 14일 할 일' });
  fireEvent.dragEnter(weekDay, { dataTransfer });
  expect(weekDay).toHaveAttribute('data-drop-hovered', 'true');
  fireEvent.drop(screen.getByLabelText('보관함 드롭 구역'), { dataTransfer });
  expect(weekDay).toHaveAttribute('data-drop-eligible', 'false');
  expect(weekDay).toHaveAttribute('data-drop-hovered', 'false');
});

it('marks week columns eligible before hover when a Todo starts dragging outside the board', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:external'),
    types: ['application/x-serinder-item'], effectAllowed: '', dropEffect: '',
  };
  render(<><button draggable>외부 Todo</button><WeekBoard weekStart="2026-07-12" items={[]}
    selectedDate="2026-07-14" onPrevious={vi.fn()} onNext={vi.fn()} onThisWeek={vi.fn()}
    onShowMonth={vi.fn()} onSelectDate={vi.fn()} onSelectItem={vi.fn()} onToggle={vi.fn()}
    onCreate={vi.fn()} /></>);

  fireEvent.dragStart(screen.getByRole('button', { name: '외부 Todo' }), { dataTransfer });
  expect(screen.getByRole('region', { name: '2026년 7월 18일 할 일' }))
    .toHaveAttribute('data-drop-eligible', 'true');
});

it('schedules an external Todo over an existing week card instead of treating it as an in-day reorder', () => {
  const onDropItem = vi.fn();
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:external'),
    types: ['application/x-serinder-item'], effectAllowed: '', dropEffect: '',
  };
  render(<><button draggable>외부 Todo</button><WeekBoard weekStart="2026-07-12"
    items={[item('scheduled', '예정된 일정')]} selectedDate="2026-07-14"
    onPrevious={vi.fn()} onNext={vi.fn()} onThisWeek={vi.fn()} onShowMonth={vi.fn()}
    onSelectDate={vi.fn()} onSelectItem={vi.fn()} onToggle={vi.fn()} onCreate={vi.fn()}
    onDropItem={onDropItem} onReorder={onReorder} /></>);

  fireEvent.dragStart(screen.getByRole('button', { name: '외부 Todo' }), { dataTransfer });
  fireEvent.drop(screen.getByRole('listitem', { name: '예정된 일정 일정' }), { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:external', '2026-07-14');
  expect(onReorder).not.toHaveBeenCalled();
});

it('starts ordering from the whole card while the grip remains a visual hint', () => {
  const onReorder = vi.fn();
  let removePreview: FrameRequestCallback | undefined;
  const animationFrame = vi.spyOn(window, 'requestAnimationFrame')
    .mockImplementation((callback) => { removePreview = callback; return 1; });
  let previewContext = '';
  const setDragImage = vi.fn((preview: HTMLElement) => {
    previewContext = preview.parentElement?.className ?? '';
  });
  const dataTransfer = {
    setData: vi.fn(), setDragImage, getData: vi.fn(), effectAllowed: '', dropEffect: '',
  };
  render(<TodayPanel date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onReorder={onReorder} />);

  expect(screen.queryByRole('button', { name: /위로 이동|아래로 이동/ })).not.toBeInTheDocument();
  const card = screen.getByRole('listitem', { name: '첫 번째 일정' });
  vi.spyOn(card, 'getBoundingClientRect').mockReturnValue({
    top: 100, bottom: 172, left: 40, right: 280, width: 240, height: 72, x: 40, y: 100, toJSON: () => ({}),
  });
  fireEvent.dragStart(screen.getByRole('button', { name: '첫 번째 일정 열기' }), {
    dataTransfer, clientX: 92, clientY: 126,
  });
  expect(dataTransfer.setData).toHaveBeenCalledWith('application/x-serinder-item', 'PERSONAL_TODO:first');
  const preview = setDragImage.mock.calls[0][0] as HTMLElement;
  expect(preview).not.toBe(card);
  expect(preview).toHaveClass('today-item', 'todo-drag-preview-card');
  expect(preview).toHaveStyle({ width: '240px', height: '72px', overflow: 'hidden' });
  expect(previewContext).toContain('todo-drag-preview-host today-list');
  expect(preview.parentElement).toHaveStyle({
    width: '240px',
    height: '72px',
    margin: '0px',
    padding: '0px',
    overflow: 'hidden',
    background: 'transparent',
  });
  expect(preview.style.clipPath).toContain('inset(0 round');
  expect(setDragImage).toHaveBeenCalledWith(preview, 20, 20);
  expect(preview).toBeInTheDocument();
  removePreview?.(0);
  expect(preview).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '첫 번째 일정 이동' })).not.toBeInTheDocument();
  animationFrame.mockRestore();
});

it('shows and drops into the exact insertion slot', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodayPanel date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onReorder={onReorder} />);

  fireEvent.dragStart(screen.getByRole('listitem', { name: '첫 번째 일정' }), { dataTransfer });
  const slot = screen.getByLabelText('두 번째 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-active', 'true');
  expect(screen.getByText('여기에 놓기')).toBeInTheDocument();
  fireEvent.drop(slot, { dataTransfer });
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 1);
});

it('uses the release row to drop before or on a target card in one attempt', () => {
  const onReorder = vi.fn();
  const onDropItem = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<TodayPanel date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()}
    onDropItem={onDropItem} onReorder={onReorder} />);

  const card = screen.getByRole('listitem', { name: '첫 번째 일정' });
  const target = screen.getByLabelText('두 번째 완료').closest('li');
  expect(target).not.toBeNull();
  vi.spyOn(target!, 'getBoundingClientRect').mockReturnValue({
    top: 100, bottom: 180, left: 0, right: 300, width: 300, height: 80, x: 0, y: 100, toJSON: () => ({}),
  });

  fireEvent.dragStart(card, { dataTransfer });
  const beforeTarget = createEvent.drop(target!, { dataTransfer });
  Object.defineProperty(beforeTarget, 'clientY', { value: 80 });
  fireEvent(target!, beforeTarget);
  expect(onReorder).toHaveBeenLastCalledWith('PERSONAL_TODO:first', 1);

  fireEvent.dragStart(card, { dataTransfer });
  const onTarget = createEvent.drop(target!, { dataTransfer });
  Object.defineProperty(onTarget, 'clientY', { value: 140 });
  fireEvent(target!, onTarget);
  expect(onReorder).toHaveBeenLastCalledWith('PERSONAL_TODO:first', 2);
  expect(onDropItem).not.toHaveBeenCalled();
});

it('still schedules a sidebar todo when it is dropped over a day card', () => {
  const onDropItem = vi.fn();
  const dataTransfer = {
    getData: vi.fn().mockReturnValue('PERSONAL_TODO:sidebar'), dropEffect: '',
  };
  render(<TodayPanel date="2026-07-14" items={[item('scheduled', '예정된 일정')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onDropItem={onDropItem} />);

  const target = screen.getByLabelText('예정된 일정 완료').closest('li');
  expect(target).not.toBeNull();
  fireEvent.drop(target!, { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:sidebar');
});

it('accepts a todo drop on an empty selected date', () => {
  const onDropItem = vi.fn();
  const dataTransfer = { getData: vi.fn().mockReturnValue('PERSONAL_TODO:todo-1'), dropEffect: '' };
  render(<TodayPanel date="2026-07-18" items={[]} error="" onToggle={vi.fn()} onSelect={vi.fn()}
    onCreate={vi.fn()} onDropItem={onDropItem} />);
  fireEvent.drop(screen.getByLabelText('2026-07-18 Todo 놓기'), { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:todo-1');
});

it('moves a weekly card to another day without exposing an exact target slot', () => {
  const onReorder = vi.fn();
  const onDropItem = vi.fn();
  const source = item('source', '화요일 일정');
  const target = {
    ...item('target', '수요일 일정'),
    startsAt: '2026-07-15T00:00:00Z',
    displayOrderByDate: { '2026-07-15': 0 },
  };
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue(''),
    effectAllowed: '', dropEffect: '',
  };
  render(<WeekBoard weekStart="2026-07-12" items={[source, target]} selectedDate="2026-07-14"
    onPrevious={vi.fn()} onNext={vi.fn()} onThisWeek={vi.fn()} onShowMonth={vi.fn()}
    onSelectDate={vi.fn()} onSelectItem={vi.fn()} onToggle={vi.fn()} onCreate={vi.fn()}
    onDropItem={onDropItem} onReorder={onReorder} />);

  fireEvent.dragStart(screen.getByRole('listitem', { name: '화요일 일정 일정' }), { dataTransfer });
  const slot = screen.getByLabelText('수요일 일정 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-active', 'false');
  expect(slot).not.toHaveTextContent('여기에 놓기');
  fireEvent.drop(screen.getByLabelText('2026-07-15 Todo 놓기'), { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:source', '2026-07-15');
  expect(onReorder).not.toHaveBeenCalled();
});

it('offers right-click actions for every calendar card on month and day surfaces', () => {
  const onContextMenu = vi.fn();
  const personal = item('personal', '개인 할 일');
  const imported: CalendarItem = {
    ...item('imported', '가져온 일정'), type: 'IMPORTED_EVENT', courseId: 'course-1', courseName: '자료구조',
  };
  const common = {
    items: [personal, imported], selectedDate: '2026-07-14', onPrevious: vi.fn(), onNext: vi.fn(),
    onSelectDate: vi.fn(), onSelectItem: vi.fn(), onContextMenu,
  };
  const { unmount } = render(<CalendarBoard {...common} month={new Date(2026, 6, 1)}
    onToday={vi.fn()} onExpandWeek={vi.fn()} />);
  fireEvent.contextMenu(screen.getByRole('button', { name: '개인 할 일' }), { clientX: 10, clientY: 20 });
  fireEvent.contextMenu(screen.getByRole('button', { name: '가져온 일정' }), { clientX: 30, clientY: 40 });
  expect(onContextMenu).toHaveBeenCalledTimes(2);
  expect(onContextMenu).toHaveBeenCalledWith(personal, 10, 20);
  expect(onContextMenu).toHaveBeenCalledWith(imported, 30, 40);
  unmount();

  onContextMenu.mockClear();
  render(<TodayPanel date="2026-07-14" items={[personal, imported]} error="" onToggle={vi.fn()}
    onSelect={vi.fn()} onCreate={vi.fn()} onContextMenu={onContextMenu} />);
  fireEvent.contextMenu(screen.getByRole('listitem', { name: '개인 할 일 일정' }), { clientX: 50, clientY: 60 });
  fireEvent.contextMenu(screen.getByRole('listitem', { name: '가져온 일정 일정' }), { clientX: 70, clientY: 80 });
  expect(onContextMenu).toHaveBeenCalledTimes(2);
  expect(onContextMenu).toHaveBeenCalledWith(personal, 50, 60);
  expect(onContextMenu).toHaveBeenCalledWith(imported, 70, 80);
});

it('keeps compact cards to the title and deadline without time or arrow controls', () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2026-07-13T15:00:00Z'));
  const timed = { ...item('first', '시간 일정'), allDay: false,
    startsAt: '2026-07-14T00:00:00Z', endsAt: '2026-07-14T02:00:00Z' };
  render(<TodayPanel date="2026-07-14" items={[timed, item('second', '두 번째')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} onReorder={vi.fn()} />);
  expect(screen.queryByText('09:00–11:00')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: '시간 일정 일정 열기' }))
    .toHaveTextContent('시간 일정미분류•기타오늘 마감');
  expect(screen.queryByRole('button', { name: /위로 이동|아래로 이동/ })).not.toBeInTheDocument();
  vi.useRealTimers();
});

it('moves an overflowing title once by its exact hidden width', () => {
  render(<TodayPanel date="2026-07-14" items={[item('long', '아주 길어서 끝까지 보이지 않는 일정 제목')]}
    error="" onToggle={vi.fn()} onSelect={vi.fn()} onCreate={vi.fn()} />);
  const measure = document.querySelector<HTMLElement>('.overflow-title-measure');
  expect(measure).not.toBeNull();
  if (!measure) return;
  Object.defineProperties(measure, {
    scrollWidth: { configurable: true, value: 320 },
  });
  Object.defineProperty(measure.closest('.overflow-title'), 'clientWidth', { configurable: true, value: 100 });
  fireEvent(window, new Event('resize'));

  const marquee = measure.closest('.overflow-title')!;
  expect(marquee).toHaveAttribute('data-overflow', 'true');
  expect(marquee).toHaveStyle('--marquee-distance: 220px');
  expect(marquee).toHaveStyle('--marquee-duration: 4s');
  expect(marquee.querySelectorAll('.overflow-title-track')).toHaveLength(1);
});

it('uses the shared overflow title on month chips', () => {
  render(<CalendarBoard month={new Date(2026, 6, 1)} items={[item('month-long', '월간의 아주 긴 일정 제목')]}
    selectedDate="2026-07-14" onPrevious={vi.fn()} onNext={vi.fn()} onToday={vi.fn()}
    onExpandWeek={vi.fn()} onSelectDate={vi.fn()} onSelectItem={vi.fn()} />);

  expect(screen.getByRole('button', { name: '월간의 아주 긴 일정 제목' })
    .querySelector('.overflow-title')).not.toBeNull();
});
