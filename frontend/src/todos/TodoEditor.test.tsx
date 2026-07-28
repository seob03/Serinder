import { createEvent, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { CalendarItem } from '../api/calendar';
import { TodoEditor } from './TodoEditor';

afterEach(() => sessionStorage.clear());

it('preserves an existing timed todo time and submits a Seoul time as an ISO instant', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  const item: CalendarItem = {
    type: 'PERSONAL_TODO', id: 'todo-1', title: '발표 준비', note: null,
    startsAt: '2026-07-14T00:30:00Z', endsAt: null, allDay: false,
    completed: false, completedAt: null, color: '#7B2336', courseId: null, courseName: null,
    important: false, folderId: null, folderName: null, displayOrder: 0,
    displayOrderByDate: { '2026-07-14': 0 },
  };
  render(<TodoEditor item={item} selectedDate="2026-07-14" onSave={onSave} onDelete={vi.fn()} onClose={vi.fn()} />);

  expect(screen.getByLabelText('시작 시간')).toHaveValue('09:30');
  fireEvent.change(screen.getByLabelText('시작 시간'), { target: { value: '10:15' } });
  fireEvent.click(screen.getByRole('button', { name: '변경 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    allDay: false,
    dueAt: '2026-07-14T01:15:00.000Z',
  })));
});

it('submits a date only for an all-day todo', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" onSave={onSave} onClose={vi.fn()} />);

  expect(screen.queryByLabelText('할 일 시간')).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '책 반납' } });
  fireEvent.change(screen.getByLabelText('부가 설명 또는 과목명'), { target: { value: '자료구조' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    allDay: true,
    dueAt: '2026-07-14',
    subject: '자료구조',
  })));
});

it('offers existing course names and submits a blank subject as unclassified', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14"
    courses={[{ id: 'course-1', name: '운영체제', color: '#2563EB' }]}
    onSave={onSave} onClose={vi.fn()} />);

  const subject = screen.getByLabelText('부가 설명 또는 과목명');
  expect(subject).toHaveAttribute('placeholder', '미분류•기타');
  expect(document.querySelector('option[value="운영체제"]')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '개인 할 일' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ subject: null })));
});

it('keeps the compact delete action beside close in the editor header', () => {
  const item: CalendarItem = {
    type: 'PERSONAL_TODO', id: 'todo-delete', title: '삭제할 일', note: null,
    startsAt: '2026-07-14T00:00:00Z', endsAt: null, allDay: true,
    completed: false, completedAt: null, color: '#7B2336', courseId: null, courseName: '미분류•기타',
    important: false, folderId: null, folderName: null, displayOrder: 0, displayOrderByDate: {},
  };
  const onDelete = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor item={item} selectedDate="2026-07-14"
    onSave={vi.fn()} onDelete={onDelete} onClose={vi.fn()} />);

  const actions = screen.getByRole('button', { name: '삭제' }).parentElement;
  expect(actions).toHaveClass('todo-editor-header-actions');
  expect(within(actions!).getByRole('button', { name: '닫기' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '할 일 삭제' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '삭제' }));
  const dialog = screen.getByRole('dialog', { name: '할 일 삭제 확인' });
  expect(within(dialog).getByText('삭제하면 복구할 수 없습니다.')).toBeInTheDocument();
  expect(onDelete).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole('button', { name: '삭제' }));
  expect(onDelete).toHaveBeenCalledOnce();
});

it('clears an unfinished new-todo draft whenever the editor closes', () => {
  const onClose = vi.fn();
  const { unmount } = render(<TodoEditor selectedDate="2026-07-14"
    onSave={vi.fn()} onClose={onClose} />);
  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '남지 않아야 할 제목' } });
  fireEvent.click(screen.getByRole('button', { name: '취소' }));
  expect(onClose).toHaveBeenCalledOnce();
  unmount();

  render(<TodoEditor selectedDate="2026-07-15" onSave={vi.fn()} onClose={vi.fn()} />);
  expect(screen.getByLabelText('할 일 제목')).toHaveValue('');
});

it('styles the optional suffix separately and uses an accessible important toggle card', () => {
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()} />);

  expect(screen.getByText('(선택)')).toHaveClass('optional-label');
  expect(screen.getByText('(선택)').parentElement).toHaveClass('field-label-line');
  const important = screen.getByLabelText('중요한 할 일');
  expect(important.closest('label')).toHaveClass('important-toggle');
  expect(important.closest('label')).toHaveTextContent('중요 일정');
  expect(important.closest('label')?.querySelector('svg')).toBeInTheDocument();
});

it('adds, reorders, and deletes only custom colors from the shared palette', async () => {
  const palette = [
    { id: 'pink', color: '#DB2777', builtIn: true, displayOrder: 0 },
    { id: 'yellow', color: '#CA8A04', builtIn: true, displayOrder: 1 },
    { id: 'custom', color: '#123456', builtIn: false, displayOrder: 2 },
  ];
  const onAddColor = vi.fn().mockResolvedValue(undefined);
  const onDeleteColor = vi.fn().mockResolvedValue(undefined);
  const onReorderColors = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()}
    palette={palette} onAddColor={onAddColor} onDeleteColor={onDeleteColor}
    onReorderColors={onReorderColors} />);

  expect(screen.getAllByRole('radio', { name: /색상/ })).toHaveLength(3);
  fireEvent.click(screen.getByRole('button', { name: '커스텀 색상 추가' }));
  const addDialog = screen.getByRole('dialog', { name: '커스텀 색상 추가' });
  fireEvent.change(within(addDialog).getByLabelText('HEX 색상'), { target: { value: '#ABCDEF' } });
  fireEvent.click(within(addDialog).getByRole('button', { name: '색상 추가' }));
  await waitFor(() => expect(onAddColor).toHaveBeenCalledWith('#ABCDEF'));
  await waitFor(() => expect(screen.queryByRole('dialog', { name: '커스텀 색상 추가' })).not.toBeInTheDocument());

  fireEvent.click(screen.getByRole('button', { name: '색상 편집' }));
  expect(screen.queryByRole('button', { name: '#DB2777 색상 삭제' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '#123456 색상 삭제' }));
  expect(onDeleteColor).toHaveBeenCalledWith('custom');

  const customSwatch = screen.getByLabelText('#123456 색상 이동');
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart(customSwatch, { dataTransfer });
  const firstSlot = screen.getByLabelText('1번째 색상 위치');
  fireEvent.dragEnter(firstSlot, { dataTransfer });
  expect(screen.getAllByRole('radio', { name: /색상/ }).map((radio) => radio.getAttribute('value')))
    .toEqual(['#DB2777', '#CA8A04', '#123456']);
  fireEvent.drop(firstSlot, { dataTransfer });
  expect(onReorderColors).toHaveBeenCalledWith(['custom', 'pink', 'yellow']);
});

it('moves the active gap immediately between adjacent color insertion slots', () => {
  const palette = [
    { id: 'pink', color: '#DB2777', builtIn: true, displayOrder: 0 },
    { id: 'yellow', color: '#CA8A04', builtIn: true, displayOrder: 1 },
    { id: 'custom', color: '#123456', builtIn: false, displayOrder: 2 },
  ];
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()}
    palette={palette} onReorderColors={vi.fn()} />);
  fireEvent.click(screen.getByRole('button', { name: '색상 편집' }));

  const source = screen.getByLabelText('#123456 색상 이동');
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn(), effectAllowed: '', dropEffect: '',
  };
  fireEvent.dragStart(source, { dataTransfer });
  const firstSlot = screen.getByLabelText('1번째 색상 위치');
  const secondSlot = screen.getByLabelText('2번째 색상 위치');
  fireEvent.dragEnter(firstSlot, { dataTransfer });
  expect(firstSlot).toHaveAttribute('data-gap-open', 'true');
  fireEvent.dragEnter(secondSlot, { dataTransfer });
  expect(firstSlot).toHaveAttribute('data-gap-open', 'false');
  expect(secondSlot).toHaveAttribute('data-gap-open', 'true');
});

it('opens and drops into the insertion slot between adjacent color centers', () => {
  const palette = [
    { id: 'pink', color: '#DB2777', builtIn: true, displayOrder: 0 },
    { id: 'yellow', color: '#CA8A04', builtIn: true, displayOrder: 1 },
    { id: 'custom', color: '#123456', builtIn: false, displayOrder: 2 },
  ];
  const onReorderColors = vi.fn();
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()}
    palette={palette} onReorderColors={onReorderColors} />);
  fireEvent.click(screen.getByRole('button', { name: '색상 편집' }));
  const data = new Map<string, string>();
  const dataTransfer = {
    setData: vi.fn((type: string, value: string) => data.set(type, value)),
    getData: vi.fn((type: string) => data.get(type) ?? ''),
    effectAllowed: '', dropEffect: '',
  };

  fireEvent.dragStart(screen.getByLabelText('#123456 색상 이동'), { dataTransfer });
  const slot = screen.getByLabelText('2번째 색상 위치');
  fireEvent.dragEnter(slot, { dataTransfer });
  expect(slot).toHaveAttribute('data-gap-open', 'true');
  fireEvent.drop(slot, { dataTransfer });
  expect(onReorderColors).toHaveBeenCalledWith(['pink', 'custom', 'yellow']);
});

it('selects the gap between two color centers without requiring the pointer to hit a swatch', () => {
  const palette = [
    { id: 'pink', color: '#DB2777', builtIn: true, displayOrder: 0 },
    { id: 'yellow', color: '#CA8A04', builtIn: true, displayOrder: 1 },
    { id: 'custom', color: '#123456', builtIn: false, displayOrder: 2 },
  ];
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()}
    palette={palette} onReorderColors={vi.fn()} />);
  fireEvent.click(screen.getByRole('button', { name: '색상 편집' }));
  const entries = Array.from(document.querySelectorAll<HTMLElement>('.todo-palette-entry'));
  entries.forEach((entry, index) => vi.spyOn(entry, 'getBoundingClientRect').mockReturnValue({
    top: 0, bottom: 30, left: index * 20, right: index * 20 + 20,
    width: 20, height: 30, x: index * 20, y: 0, toJSON: () => ({}),
  }));
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn(), effectAllowed: '', dropEffect: '',
  };

  fireEvent.dragStart(screen.getByLabelText('#123456 색상 이동'), { dataTransfer });
  const swatches = document.querySelector('.todo-palette-swatches')!;
  const betweenCenters = createEvent.dragOver(swatches, { dataTransfer });
  Object.defineProperty(betweenCenters, 'clientX', { value: 20 });
  fireEvent(swatches, betweenCenters);

  expect(screen.getByLabelText('2번째 색상 위치')).toHaveAttribute('data-gap-open', 'true');
});

it('uses the nearest palette row when custom colors wrap onto another line', () => {
  const palette = [
    { id: 'pink', color: '#DB2777', builtIn: true, displayOrder: 0 },
    { id: 'yellow', color: '#CA8A04', builtIn: true, displayOrder: 1 },
    { id: 'green', color: '#16A34A', builtIn: true, displayOrder: 2 },
    { id: 'custom', color: '#123456', builtIn: false, displayOrder: 3 },
  ];
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()}
    palette={palette} onReorderColors={vi.fn()} />);
  fireEvent.click(screen.getByRole('button', { name: '색상 편집' }));
  const entries = Array.from(document.querySelectorAll<HTMLElement>('.todo-palette-entry'));
  const positions = [
    { left: 0, top: 0 }, { left: 20, top: 0 },
    { left: 0, top: 30 }, { left: 20, top: 30 },
  ];
  entries.forEach((entry, index) => vi.spyOn(entry, 'getBoundingClientRect').mockReturnValue({
    ...positions[index], bottom: positions[index].top + 20, right: positions[index].left + 20,
    width: 20, height: 20, x: positions[index].left, y: positions[index].top, toJSON: () => ({}),
  }));
  const dataTransfer = {
    setData: vi.fn(), getData: vi.fn(), effectAllowed: '', dropEffect: '',
  };

  fireEvent.dragStart(screen.getByLabelText('#123456 색상 이동'), { dataTransfer });
  const swatches = document.querySelector('.todo-palette-swatches')!;
  const secondRow = createEvent.dragOver(swatches, { dataTransfer });
  Object.defineProperty(secondRow, 'clientX', { value: 20 });
  Object.defineProperty(secondRow, 'clientY', { value: 40 });
  fireEvent(swatches, secondRow);

  expect(screen.getByLabelText('4번째 색상 위치')).toHaveAttribute('data-gap-open', 'true');
});

it('keeps start and end dates in one grid and exposes the styled all-day switch', () => {
  render(<TodoEditor selectedDate="2026-07-14" onSave={vi.fn()} onClose={vi.fn()} />);

  const dates = screen.getByLabelText('할 일 날짜').closest('.todo-date-grid');
  expect(dates).toContainElement(screen.getByLabelText('종료 날짜'));
  expect(screen.getByLabelText('하루 종일').closest('label')).toHaveClass('all-day-toggle');
});

it('submits an inclusive all-day range without mixing in library folder assignment', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" onSave={onSave} onClose={vi.fn()} />);

  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '시험 준비' } });
  fireEvent.change(screen.getByLabelText('종료 날짜'), { target: { value: '2026-07-16' } });
  fireEvent.click(screen.getByRole('radio', { name: '#2563EB 색상' }));
  const important = screen.getByLabelText('중요한 할 일');
  expect(important.closest('label')).toHaveClass('important-toggle');
  fireEvent.click(important);
  expect(screen.queryByLabelText('할 일 폴더')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    dueAt: '2026-07-14',
    endsAt: '2026-07-17',
    allDay: true,
    color: '#2563EB',
    important: true,
    folderId: null,
  })));
});

it('submits timed start and end instants in Korea time', async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<TodoEditor selectedDate="2026-07-14" onSave={onSave} onClose={vi.fn()} />);

  fireEvent.change(screen.getByLabelText('할 일 제목'), { target: { value: '발표 연습' } });
  fireEvent.click(screen.getByLabelText('하루 종일'));
  fireEvent.change(screen.getByLabelText('시작 시간'), { target: { value: '10:30' } });
  fireEvent.change(screen.getByLabelText('종료 시간'), { target: { value: '12:00' } });
  fireEvent.click(screen.getByRole('button', { name: '할 일 저장' }));

  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
    dueAt: '2026-07-14T01:30:00.000Z',
    endsAt: '2026-07-14T03:00:00.000Z',
    allDay: false,
  })));
});
