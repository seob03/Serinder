import { createEvent, fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { CalendarBoard } from './CalendarBoard';
import { TodayPanel } from './TodayPanel';
import { WeekBoard } from './WeekBoard';

const item = (id: string, title: string): CalendarItem => ({
  type: 'PERSONAL_TODO', id, title, startsAt: '2026-07-14T00:00:00Z', endsAt: null,
  allDay: true, completed: false, completedAt: null, note: null, color: '#2563EB',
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

  const slot = screen.getByLabelText('두 번째 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-active', 'true');
  expect(screen.getByText('여기에 놓기')).toBeInTheDocument();
  fireEvent.drop(slot, { dataTransfer });
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 'PERSONAL_TODO:second', 'before');
});

it('drops on either half of a target card in one attempt', () => {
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
  const upperHalf = createEvent.dragOver(target!, { dataTransfer });
  Object.defineProperty(upperHalf, 'clientY', { value: 120 });
  fireEvent(target!, upperHalf);
  fireEvent.drop(target!, { dataTransfer });
  expect(onReorder).toHaveBeenLastCalledWith('PERSONAL_TODO:first', 'PERSONAL_TODO:second', 'before');

  fireEvent.dragStart(card, { dataTransfer });
  const lowerHalf = createEvent.dragOver(target!, { dataTransfer });
  Object.defineProperty(lowerHalf, 'clientY', { value: 160 });
  fireEvent(target!, lowerHalf);
  fireEvent.drop(target!, { dataTransfer });
  expect(onReorder).toHaveBeenLastCalledWith('PERSONAL_TODO:first', 'PERSONAL_TODO:second', 'after');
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

it('keeps the dragged item visible to another week column and preserves the target slot', () => {
  const onReorder = vi.fn();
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
    onReorder={onReorder} />);

  fireEvent.dragStart(screen.getByRole('listitem', { name: '화요일 일정 일정' }), { dataTransfer });
  const slot = screen.getByLabelText('수요일 일정 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-active', 'true');
  fireEvent.drop(slot, { dataTransfer });
  expect(onReorder).toHaveBeenCalledWith(
    'PERSONAL_TODO:source', 'PERSONAL_TODO:target', '2026-07-15', 'before',
  );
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
