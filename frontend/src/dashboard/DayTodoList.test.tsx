import { act, createEvent, fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { DayTodoList } from './DayTodoList';

const item = (id: string, title: string): CalendarItem => ({
  type: 'PERSONAL_TODO', id, title, startsAt: '2026-07-14T00:00:00Z', endsAt: null,
  allDay: true, completed: false, completedAt: null, color: '#2563EB',
  courseId: null, courseName: null, important: false, displayOrder: 0,
  displayOrderByDate: { '2026-07-14': 0 },
});

it('checks and opens a dated todo card', () => {
  const onToggle = vi.fn();
  const onSelect = vi.fn();
  const todo = item('todo-1', '자료구조 복습');
  render(<DayTodoList date="2026-07-14" items={[todo]} onToggle={onToggle} onSelect={onSelect} />);

  fireEvent.click(screen.getByRole('checkbox', { name: '자료구조 복습 완료' }));
  expect(onToggle).toHaveBeenCalledWith(todo);
  fireEvent.click(screen.getByRole('button', { name: '자료구조 복습 일정 열기' }));
  expect(onSelect).toHaveBeenCalledWith(todo);
});

it('drops an unscheduled todo on an empty date', () => {
  const onDropItem = vi.fn();
  const dataTransfer = { getData: vi.fn().mockReturnValue('PERSONAL_TODO:todo-1'), dropEffect: '' };
  render(<DayTodoList date="2026-07-18" items={[]} onToggle={vi.fn()} onSelect={vi.fn()} onDropItem={onDropItem} />);

  fireEvent.drop(screen.getByLabelText('2026-07-18 Todo 놓기'), { dataTransfer });
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:todo-1');
});

it('hides exact insertion guides and appends a Todo dragged from another list', () => {
  const onDropItem = vi.fn();
  const onReorder = vi.fn();
  const dataTransfer = {
    getData: vi.fn().mockReturnValue('PERSONAL_TODO:external'), dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[item('scheduled', '예정된 일정')]}
    onToggle={vi.fn()} onSelect={vi.fn()} draggedItemKey="PERSONAL_TODO:external"
    onDropItem={onDropItem} onReorder={onReorder} />);

  const slot = screen.getByLabelText('예정된 일정 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(screen.queryByText('여기에 놓기')).not.toBeInTheDocument();

  const surface = screen.getByLabelText('2026-07-14 Todo 놓기');
  fireEvent.dragOver(surface, { dataTransfer });
  expect(surface).toHaveAttribute('data-external-drop-active', 'true');
  expect(screen.getByText('여기에 놓기')).toBeInTheDocument();
  fireEvent.drop(surface, { dataTransfer });
  expect(surface).toHaveAttribute('data-external-drop-active', 'false');
  expect(screen.queryByText('여기에 놓기')).not.toBeInTheDocument();
  expect(onDropItem).toHaveBeenCalledWith('PERSONAL_TODO:external');
  expect(onReorder).not.toHaveBeenCalled();
});

it('activates the whole Today surface from the drag type when the browser hides its payload', () => {
  const dataTransfer = {
    getData: vi.fn().mockReturnValue(''),
    types: ['application/x-serinder-item'],
    dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[item('scheduled', '예정된 일정')]}
    onToggle={vi.fn()} onSelect={vi.fn()} onDropItem={vi.fn()} />);

  const surface = screen.getByLabelText('2026-07-14 Todo 놓기');
  fireEvent.dragOver(surface, { dataTransfer });

  expect(surface).toHaveAttribute('data-external-drop-active', 'true');
});

it('shows and drops into the exact insertion slot', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    onToggle={vi.fn()} onSelect={vi.fn()} onReorder={onReorder} />);

  fireEvent.dragStart(screen.getByRole('listitem', { name: '첫 번째 일정' }), { dataTransfer });
  const slot = screen.getByLabelText('두 번째 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-active', 'true');
  fireEvent.drop(slot, { dataTransfer });
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 1);
});

it('uses the release coordinate on a target card', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    onToggle={vi.fn()} onSelect={vi.fn()} onReorder={onReorder} />);
  const target = screen.getByLabelText('두 번째 완료').closest('li')!;
  vi.spyOn(target, 'getBoundingClientRect').mockReturnValue({
    top: 100, bottom: 180, left: 0, right: 300, width: 300, height: 80, x: 0, y: 100, toJSON: () => ({}),
  });

  fireEvent.dragStart(screen.getByRole('listitem', { name: '첫 번째 일정' }), { dataTransfer });
  fireDropAt(target, dataTransfer, 160);
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 2);
});

it('uses the latest release coordinate when drag and drop happen in one render frame', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    onToggle={vi.fn()} onSelect={vi.fn()} onReorder={onReorder} />);
  const source = screen.getByRole('listitem', { name: '첫 번째 일정' });
  const target = screen.getByRole('listitem', { name: '두 번째 일정' });
  vi.spyOn(target, 'getBoundingClientRect').mockReturnValue({
    top: 100, bottom: 180, left: 0, right: 300, width: 300, height: 80, x: 0, y: 100, toJSON: () => ({}),
  });

  fireEvent.dragStart(source, { dataTransfer });
  act(() => {
    fireDropAt(target, dataTransfer, 160);
  });

  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 2);
});

it('reorders from the card body even when shared drag state clears before drop', () => {
  const onDropItem = vi.fn();
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  const todos = [item('first', '첫 번째'), item('second', '두 번째')];
  const common = {
    date: '2026-07-14', items: todos, onToggle: vi.fn(), onSelect: vi.fn(),
    onDropItem, onReorder,
  };
  const { rerender } = render(<DayTodoList {...common} draggedItemKey="PERSONAL_TODO:first" />);
  const target = screen.getByRole('listitem', { name: '두 번째 일정' });
  vi.spyOn(target, 'getBoundingClientRect').mockReturnValue({
    top: 100, bottom: 180, left: 0, right: 300, width: 300, height: 80, x: 0, y: 100, toJSON: () => ({}),
  });

  const lowerHalf = createEvent.dragOver(target, { dataTransfer });
  Object.defineProperty(lowerHalf, 'clientY', { value: 160 });
  fireEvent(target, lowerHalf);
  rerender(<DayTodoList {...common} draggedItemKey={null} />);
  fireDropAt(target, dataTransfer, 160);

  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:first', 2);
  expect(onDropItem).not.toHaveBeenCalled();
});

it('clears an active insertion marker when the shared drag ends elsewhere', () => {
  const todos = [item('first', '첫 번째'), item('second', '두 번째')];
  const { rerender } = render(<DayTodoList date="2026-07-14" items={todos}
    onToggle={vi.fn()} onSelect={vi.fn()} draggedItemKey="PERSONAL_TODO:first" />);
  const slot = screen.getByLabelText('두 번째 일정 앞에 놓기');
  fireEvent.dragEnter(slot, { dataTransfer: { getData: vi.fn(), dropEffect: '' } });
  expect(screen.getByText('여기에 놓기')).toBeInTheDocument();

  rerender(<DayTodoList date="2026-07-14" items={todos}
    onToggle={vi.fn()} onSelect={vi.fn()} draggedItemKey={null} />);
  expect(screen.queryByText('여기에 놓기')).not.toBeInTheDocument();
  expect(slot).toHaveAttribute('data-active', 'false');
});

it('visually hides only the dragged card and shows one insertion guide', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[item('first', '첫 번째'), item('second', '두 번째')]}
    onToggle={vi.fn()} onSelect={vi.fn()} />);

  const source = screen.getByRole('listitem', { name: '첫 번째 일정' });
  const slot = screen.getByLabelText('두 번째 일정 앞에 놓기');
  fireEvent.dragStart(source, { dataTransfer });
  expect(source).toHaveAttribute('data-drag-source', 'true');
  expect(source).toHaveClass('is-drag-source');

  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-gap-open', 'true');
  expect(slot).toHaveClass('is-drop-gap');

  fireEvent.dragEnd(source, { dataTransfer });
  expect(source).toHaveAttribute('data-drag-source', 'false');
  expect(slot).toHaveAttribute('data-gap-open', 'false');
});

it('preserves the dragged card layout box and overlays a same-height insertion guide', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:three'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[
    item('one', '1번'),
    item('two', '2번'),
    item('three', '3번'),
    item('four', '4번'),
    item('five', '5번'),
  ]} onToggle={vi.fn()} onSelect={vi.fn()} />);

  const source = screen.getByRole('listitem', { name: '3번 일정' });
  vi.spyOn(source, 'getBoundingClientRect').mockReturnValue({
    top: 0, bottom: 76, left: 0, right: 300, width: 300, height: 76,
    x: 0, y: 0, toJSON: () => ({}),
  });

  fireEvent.dragStart(source, { dataTransfer });
  fireEvent.dragEnter(screen.getByLabelText('5번 일정 앞에 놓기'), { dataTransfer });

  expect(source).toHaveAttribute('data-drag-source', 'true');
  expect(source).toHaveClass('is-drag-source');
  expect(screen.getByRole('list')).toHaveStyle('--drag-card-height: 76px');
  expect(screen.getByLabelText('5번 일정 앞에 놓기')).toHaveAttribute('data-gap-open', 'true');
  expect(screen.getByText('여기에 놓기')).toBeInTheDocument();
});

it('merges both sides of the dragged source into one immediately-open home gap', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:three'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[
    item('one', '1번'),
    item('two', '2번'),
    item('three', '3번'),
    item('four', '4번'),
    item('five', '5번'),
  ]} onToggle={vi.fn()} onSelect={vi.fn()} />);

  const source = screen.getByRole('listitem', { name: '3번 일정' });
  vi.spyOn(source, 'getBoundingClientRect').mockReturnValue({
    top: 100, bottom: 176, left: 0, right: 300, width: 300, height: 76,
    x: 0, y: 100, toJSON: () => ({}),
  });
  const beforeSource = screen.getByLabelText('3번 일정 앞에 놓기');
  const homeGap = screen.getByLabelText('4번 일정 앞에 놓기');

  fireEvent.dragStart(source, { dataTransfer });

  expect(beforeSource).toHaveAttribute('data-suppressed', 'true');
  expect(homeGap).toHaveAttribute('data-gap-open', 'true');
  expect(screen.getAllByText('여기에 놓기')).toHaveLength(1);

  const upperHalf = createEvent.dragOver(source, { dataTransfer });
  Object.defineProperty(upperHalf, 'clientY', { value: 110 });
  fireEvent(source, upperHalf);
  expect(homeGap).toHaveAttribute('data-gap-open', 'true');

  const lowerHalf = createEvent.dragOver(source, { dataTransfer });
  Object.defineProperty(lowerHalf, 'clientY', { value: 170 });
  fireEvent(source, lowerHalf);
  expect(homeGap).toHaveAttribute('data-gap-open', 'true');
});

it('previews a reorder with card transforms while preserving every layout box', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:two'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[
    item('one', '1번'),
    item('two', '2번'),
    item('three', '3번'),
    item('four', '4번'),
  ]} onToggle={vi.fn()} onSelect={vi.fn()} />);

  const cards = screen.getAllByRole('listitem', { name: /\d번 일정$/ });
  cards.forEach((card, index) => {
    vi.spyOn(card, 'getBoundingClientRect').mockReturnValue({
      top: index * 80, bottom: index * 80 + 76, left: 0, right: 300,
      width: 300, height: 76, x: 0, y: index * 80, toJSON: () => ({}),
    });
  });

  fireEvent.dragStart(cards[1], { dataTransfer });
  fireEvent.dragEnter(screen.getByLabelText('4번 일정 앞에 놓기'), { dataTransfer });

  expect(cards[0]).toHaveAttribute('data-preview-shift', '0');
  expect(cards[1]).toHaveAttribute('data-preview-shift', '0');
  expect(Number(cards[2].getAttribute('data-preview-shift'))).toBeLessThan(-76);
  expect(cards[3]).toHaveAttribute('data-preview-shift', '0');
  expect(screen.getAllByText('여기에 놓기')).toHaveLength(1);
});

it('tracks every source drag coordinate without waiting for a dragover event', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:three'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[
    item('one', '1번'),
    item('two', '2번'),
    item('three', '3번'),
    item('four', '4번'),
    item('five', '5번'),
  ]} onToggle={vi.fn()} onSelect={vi.fn()} />);

  const source = screen.getByRole('listitem', { name: '3번 일정' });
  const cards = screen.getAllByRole('listitem', { name: /\d번 일정$/ });
  const list = screen.getByRole('list');
  const surface = screen.getByLabelText('2026-07-14 Todo 놓기');
  vi.spyOn(list, 'getBoundingClientRect').mockReturnValue(rect(0, 400));
  vi.spyOn(surface, 'getBoundingClientRect').mockReturnValue(rect(0, 400));
  cards.forEach((card, index) => {
    vi.spyOn(card, 'getBoundingClientRect').mockReturnValue(rect(index * 80, 76));
    Object.defineProperty(card, 'offsetTop', { configurable: true, value: index * 80 });
    Object.defineProperty(card, 'offsetHeight', { configurable: true, value: 76 });
  });

  fireEvent.dragStart(source, { dataTransfer });
  fireDragAt(source, dataTransfer, 85);
  expect(screen.getByLabelText('2번 일정 앞에 놓기')).toHaveAttribute('data-active', 'true');

  fireDragAt(source, dataTransfer, 245);
  expect(screen.getByLabelText('5번 일정 앞에 놓기')).toHaveAttribute('data-active', 'true');

  fireDragAt(source, dataTransfer, 154);
  expect(screen.getByLabelText('2번 일정 앞에 놓기')).toHaveAttribute('data-active', 'true');
  expect(screen.getAllByText('여기에 놓기')).toHaveLength(1);
});

it('tracks the pointer against the compacted rows when card heights differ', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:three'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[
    item('one', '1번'),
    item('two', '2번'),
    item('three', '3번'),
    item('four', '4번'),
    item('five', '5번'),
  ]} onToggle={vi.fn()} onSelect={vi.fn()} onReorder={onReorder} />);

  const source = screen.getByRole('listitem', { name: '3번 일정' });
  const cards = screen.getAllByRole('listitem', { name: /\d번 일정$/ });
  const list = screen.getByRole('list');
  const surface = screen.getByLabelText('2026-07-14 Todo 놓기');
  const tops = [0, 60, 160, 260, 340];
  const heights = [56, 96, 76, 76, 76];
  vi.spyOn(list, 'getBoundingClientRect').mockReturnValue(rect(0, 420));
  vi.spyOn(surface, 'getBoundingClientRect').mockReturnValue(rect(0, 420));
  cards.forEach((card, index) => {
    vi.spyOn(card, 'getBoundingClientRect').mockReturnValue(rect(tops[index], heights[index]));
    Object.defineProperty(card, 'offsetTop', { configurable: true, value: tops[index] });
    Object.defineProperty(card, 'offsetHeight', { configurable: true, value: heights[index] });
  });

  fireEvent.dragStart(source, { dataTransfer });
  fireDragAt(source, dataTransfer, 245);

  expect(screen.getByLabelText('5번 일정 앞에 놓기')).toHaveAttribute('data-active', 'true');
  expect(screen.getAllByText('여기에 놓기')).toHaveLength(1);
  fireDropAt(surface, dataTransfer, 245);
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:three', 4);
});

it('uses the drop coordinates when the Todo is released before another dragover', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:three'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[
    item('one', '1번'),
    item('two', '2번'),
    item('three', '3번'),
    item('four', '4번'),
    item('five', '5번'),
  ]} onToggle={vi.fn()} onSelect={vi.fn()} onReorder={onReorder} />);

  const source = screen.getByRole('listitem', { name: '3번 일정' });
  const cards = screen.getAllByRole('listitem', { name: /\d번 일정$/ });
  const list = screen.getByRole('list');
  const surface = screen.getByLabelText('2026-07-14 Todo 놓기');
  vi.spyOn(list, 'getBoundingClientRect').mockReturnValue(rect(0, 400));
  cards.forEach((card, index) => {
    vi.spyOn(card, 'getBoundingClientRect').mockReturnValue(rect(index * 80, 76));
    Object.defineProperty(card, 'offsetTop', { configurable: true, value: index * 80 });
    Object.defineProperty(card, 'offsetHeight', { configurable: true, value: 76 });
  });

  fireEvent.dragStart(source, { dataTransfer });
  const drop = createEvent.drop(surface, { dataTransfer });
  Object.defineProperties(drop, {
    clientX: { value: 100 },
    clientY: { value: 85 },
  });
  fireEvent(surface, drop);

  expect(onReorder).toHaveBeenCalledTimes(1);
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:three', 1);
});

it('uses the latest insertion gap after rapid drag movement', () => {
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:three'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[
    item('one', '1번'),
    item('two', '2번'),
    item('three', '3번'),
    item('four', '4번'),
    item('five', '5번'),
  ]} onToggle={vi.fn()} onSelect={vi.fn()} onReorder={onReorder} />);

  const source = screen.getByRole('listitem', { name: '3번 일정' });
  fireEvent.dragStart(source, { dataTransfer });
  act(() => {
    fireEvent.dragEnter(screen.getByLabelText('2번 일정 앞에 놓기'), { dataTransfer });
    fireEvent.dragEnter(screen.getByLabelText('4번 일정 앞에 놓기'), { dataTransfer });
    const finalSlot = screen.getByLabelText('5번 일정 앞에 놓기');
    fireEvent.dragEnter(finalSlot, { dataTransfer });
    fireEvent.drop(finalSlot, { dataTransfer });
  });

  expect(onReorder).toHaveBeenCalledTimes(1);
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:three', 4);
});

it('uses the latest insertion gap when a fast drop lands on the list surface', () => {
  const onDropItem = vi.fn();
  const onReorder = vi.fn();
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:three'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[
    item('one', '1번'),
    item('two', '2번'),
    item('three', '3번'),
    item('four', '4번'),
    item('five', '5번'),
  ]} onToggle={vi.fn()} onSelect={vi.fn()} onDropItem={onDropItem} onReorder={onReorder} />);

  const source = screen.getByRole('listitem', { name: '3번 일정' });
  const cards = screen.getAllByRole('listitem', { name: /\d번 일정$/ });
  const list = screen.getByRole('list');
  vi.spyOn(list, 'getBoundingClientRect').mockReturnValue(rect(0, 400));
  cards.forEach((card, index) => {
    vi.spyOn(card, 'getBoundingClientRect').mockReturnValue(rect(index * 80, 76));
    Object.defineProperty(card, 'offsetTop', { configurable: true, value: index * 80 });
    Object.defineProperty(card, 'offsetHeight', { configurable: true, value: 76 });
  });
  fireEvent.dragStart(source, { dataTransfer });
  fireEvent.dragEnter(screen.getByLabelText('5번 일정 앞에 놓기'), { dataTransfer });
  fireDropAt(screen.getByLabelText('2026-07-14 Todo 놓기'), dataTransfer, 245);

  expect(onReorder).toHaveBeenCalledTimes(1);
  expect(onReorder).toHaveBeenCalledWith('PERSONAL_TODO:three', 4);
  expect(onDropItem).not.toHaveBeenCalled();
});

it('activates the pointer row when native dragover events are skipped', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:three'),
    effectAllowed: '', dropEffect: '',
  };
  render(<DayTodoList date="2026-07-14" items={[
    item('one', '1번'),
    item('two', '2번'),
    item('three', '3번'),
    item('four', '4번'),
    item('five', '5번'),
  ]} onToggle={vi.fn()} onSelect={vi.fn()} />);

  const source = screen.getByRole('listitem', { name: '3번 일정' });
  const cards = screen.getAllByRole('listitem', { name: /\d번 일정$/ });
  const list = screen.getByRole('list');
  const surface = screen.getByLabelText('2026-07-14 Todo 놓기');
  vi.spyOn(list, 'getBoundingClientRect').mockReturnValue(rect(0, 400));
  vi.spyOn(surface, 'getBoundingClientRect').mockReturnValue(rect(0, 400));
  cards.forEach((card, index) => {
    vi.spyOn(card, 'getBoundingClientRect').mockReturnValue(rect(index * 80, 72));
    Object.defineProperty(card, 'offsetTop', { configurable: true, value: index * 80 });
    Object.defineProperty(card, 'offsetHeight', { configurable: true, value: 72 });
  });

  fireEvent.dragStart(source, { dataTransfer });
  fireDragAt(source, dataTransfer, 245);

  expect(screen.getByLabelText('5번 일정 앞에 놓기')).toHaveAttribute('data-gap-open', 'true');
});

it('clears the local drag source when a drop target stops event propagation', () => {
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn().mockReturnValue('PERSONAL_TODO:first'),
    effectAllowed: '', dropEffect: '',
  };
  render(<div>
    <DayTodoList date="2026-07-14" items={[item('first', '첫 번째')]}
      onToggle={vi.fn()} onSelect={vi.fn()} />
    <div aria-label="외부 드롭 구역" onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        event.preventDefault();
        event.stopPropagation();
      }} />
  </div>);

  const source = screen.getByRole('listitem', { name: '첫 번째 일정' });
  fireEvent.dragStart(source, { dataTransfer });
  expect(source).toHaveAttribute('data-drag-source', 'true');
  fireEvent.drop(screen.getByLabelText('외부 드롭 구역'), { dataTransfer });
  expect(source).toHaveAttribute('data-drag-source', 'false');
});

it('shows importance beside deadline metadata without prefixing the title', () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2030-07-14T03:00:00Z'));
  const important = {
    ...item('important', '시험 준비'),
    important: true,
    endsAt: '2030-07-18T15:00:00Z',
  };
  render(<DayTodoList date="2026-07-14" items={[important]} onToggle={vi.fn()} onSelect={vi.fn()} />);

  expect(screen.getByTitle('시험 준비')).toHaveTextContent('시험 준비');
  expect(screen.getByTitle('시험 준비')).not.toHaveTextContent('★');
  const metadata = screen.getByTestId('todo-card-meta');
  expect(within(metadata).getByText('D-4')).toBeInTheDocument();
  expect(within(metadata).getByText('중요')).toBeInTheDocument();
  expect(screen.getByLabelText('중요 일정')).toHaveClass('important-badge');
  expect(metadata).toHaveClass('todo-card-meta');
  vi.useRealTimers();
});

it('shows an importance badge even when the todo has no deadline', () => {
  render(<DayTodoList date="2026-07-14" items={[{ ...item('important', '중요 메모'), important: true }]}
    onToggle={vi.fn()} onSelect={vi.fn()} />);

  const metadata = screen.getByTestId('todo-card-meta');
  expect(within(metadata).getByText('중요')).toBeInTheDocument();
  expect(metadata).toHaveClass('is-important-only');
  expect(screen.getByLabelText('중요 일정')).toHaveClass('important-badge');
});

it('marks a checked Todo card as completed', () => {
  const completed = { ...item('completed', '완료한 일정'), completed: true };
  render(<DayTodoList date="2026-07-14" items={[completed]}
    onToggle={vi.fn()} onSelect={vi.fn()} />);

  const checkbox = screen.getByRole('checkbox', { name: '완료한 일정 완료' });
  expect(checkbox).toBeChecked();
  expect(checkbox.closest('li')).toHaveClass('is-completed');
  expect(checkbox.parentElement).toHaveClass('todo-complete-control');
  expect(checkbox.parentElement?.querySelector('svg')).toHaveAttribute('viewBox', '0 0 16 16');
});

it('shows the course at the left of the title and keeps the deadline at the right', () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2030-07-14T03:00:00Z'));
  const courseName = '아주 긴 자료구조와 알고리즘 강좌 이름';
  const due = {
    ...item('due', '마감 일정'),
    endsAt: '2030-07-18T15:00:00Z',
    courseId: 'course-1',
    courseName,
  };
  render(<DayTodoList date="2026-07-14" items={[due]} onToggle={vi.fn()} onSelect={vi.fn()} />);

  const card = screen.getByRole('button', { name: '마감 일정 일정 열기' });
  const course = within(card).getByText(courseName);
  const title = within(card).getByTitle('마감 일정');
  expect(course.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  const metadata = screen.getByTestId('todo-card-meta');
  expect(within(metadata).queryByText(courseName)).not.toBeInTheDocument();
  expect(screen.getByText('D-4')).toBeInTheDocument();
  expect(screen.queryByText(/오늘 기준/)).not.toBeInTheDocument();
  expect(screen.queryByText('할 일')).not.toBeInTheDocument();
  vi.useRealTimers();
});

it('does not add a subject line when the todo has no course name', () => {
  render(<DayTodoList date="2026-07-14" items={[item('plain', '개인 일정')]}
    onToggle={vi.fn()} onSelect={vi.fn()} />);

  expect(screen.queryByText('미분류•기타')).not.toBeInTheDocument();
});

function rect(top: number, height: number) {
  return {
    top, bottom: top + height, left: 0, right: 300, width: 300, height,
    x: 0, y: top, toJSON: () => ({}),
  };
}

function fireDragAt(
  target: Element,
  dataTransfer: { getData: ReturnType<typeof vi.fn>; dropEffect: string },
  clientY: number,
) {
  const drag = createEvent.drag(target, { dataTransfer });
  Object.defineProperties(drag, {
    clientX: { value: 100 },
    clientY: { value: clientY },
  });
  fireEvent(target, drag);
}

function fireDropAt(
  target: Element,
  dataTransfer: { getData: ReturnType<typeof vi.fn>; dropEffect: string },
  clientY: number,
) {
  const drop = createEvent.drop(target, { dataTransfer });
  Object.defineProperties(drop, {
    clientX: { value: 100 },
    clientY: { value: clientY },
  });
  fireEvent(target, drop);
}
