import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { WeeklyScheduler } from './WeeklyScheduler';
import type { CalendarItem } from '../api/calendar';
it('keeps a 10am drop aligned with the time grid in both densities', () => {
  const item = { type: 'PERSONAL_TODO', id: '1', title: '과제', startsAt: '2026-09-21T00:00:00Z', color: '#7b2336', courseName: '자료구조', plannedStartAt: null, plannedEndAt: null } as CalendarItem;
  const onUpdatePlan = vi.fn();
  render(<WeeklyScheduler weekDates={['2026-09-20','2026-09-21','2026-09-22','2026-09-23','2026-09-24','2026-09-25','2026-09-26']} items={[item]} loading={false} error="" mode="placement" onModeChange={vi.fn()} onPreviousWeek={vi.fn()} onCurrentWeek={vi.fn()} onNextWeek={vi.fn()} onSelectItem={vi.fn()} onUpdatePlan={onUpdatePlan} />);
  const transfer = { setData: vi.fn(), getData: () => 'PERSONAL_TODO:1', setDragImage: vi.fn(), effectAllowed: '', dropEffect: '' };
  const lane = screen.getByLabelText('2026-09-21 시간 배치');
  const dropAt = (y: number) => {
    fireEvent.dragStart(screen.getByRole('button', { name: '과제 상세보기' }), { dataTransfer: transfer });
    const event = new Event('drop', { bubbles: true });
    Object.assign(event, { dataTransfer: transfer, clientY: y });
    fireEvent(lane, event);
    expect(onUpdatePlan).toHaveBeenLastCalledWith(item, { plannedStartAt: '2026-09-21T01:00:00.000Z', plannedEndAt: '2026-09-21T02:00:00.000Z' });
  };
  expect(screen.getByRole('button', { name: '촘촘하게' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.queryByText('자료구조')).not.toBeInTheDocument();
  dropAt(144);
  fireEvent.click(screen.getByRole('button', { name: '여유롭게' }));
  dropAt(216);
});

it('resizes a planned block by thirty minutes at either density without opening the editor', () => {
  const item = { type: 'PERSONAL_TODO', id: '2', title: '읽기', startsAt: '2026-09-21T00:00:00Z', color: '#7b2336',
    plannedStartAt: '2026-09-21T01:00:00Z', plannedEndAt: '2026-09-21T02:00:00Z' } as CalendarItem;
  const onUpdatePlan = vi.fn();
  const onSelectItem = vi.fn();
  render(<WeeklyScheduler weekDates={['2026-09-20','2026-09-21','2026-09-22','2026-09-23','2026-09-24','2026-09-25','2026-09-26']}
    items={[item]} loading={false} error="" mode="placement" onModeChange={vi.fn()} onPreviousWeek={vi.fn()}
    onCurrentWeek={vi.fn()} onNextWeek={vi.fn()} onSelectItem={onSelectItem} onUpdatePlan={onUpdatePlan} />);
  const block = screen.getByRole('button', { name: '읽기 상세보기' });
  const handle = screen.getByRole('button', { name: '읽기 길이 조절' });
  const pointer = (target: Element | Window, type: string, y: number) => {
    const event = new Event(type, { bubbles: true });
    Object.assign(event, { clientY: y });
    fireEvent(target, event);
  };
  expect(block).toHaveStyle({ top: '144px', height: '72px' });
  for (const delta of [36, 54]) {
    if (delta === 54) fireEvent.click(screen.getByRole('button', { name: '여유롭게' }));
    pointer(handle, 'pointerdown', 100);
    pointer(window, 'pointermove', 100 + delta);
    pointer(window, 'pointerup', 100 + delta);
    expect(onUpdatePlan).toHaveBeenLastCalledWith(item, {
      plannedStartAt: '2026-09-21T01:00:00.000Z', plannedEndAt: '2026-09-21T02:30:00.000Z',
    });
    fireEvent.click(block);
    expect(onSelectItem).not.toHaveBeenCalled();
  }
});

it('starts with a compact mobile tray while keeping calendar modes available', () => {
  const width = window.innerWidth;
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 });
  const onModeChange = vi.fn();
  try {
    render(<WeeklyScheduler weekDates={['2026-09-20','2026-09-21','2026-09-22','2026-09-23','2026-09-24','2026-09-25','2026-09-26']}
      items={[]} loading={false} error="" mode="placement" onModeChange={onModeChange} onPreviousWeek={vi.fn()}
      onCurrentWeek={vi.fn()} onNextWeek={vi.fn()} onSelectItem={vi.fn()} onUpdatePlan={vi.fn()} />);
    expect(screen.getByRole('button', { name: '미배치 Todo 패널 열기' })).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(screen.getByRole('button', { name: '월간 달력' }));
    expect(onModeChange).toHaveBeenCalledWith('month');
    fireEvent.click(screen.getByRole('button', { name: '미배치 Todo 패널 열기' }));
    expect(screen.getByRole('heading', { name: '미배치 Todo' })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: '시간 배치' })).toHaveLength(1);
  } finally { Object.defineProperty(window, 'innerWidth', { configurable: true, value: width }); }
});

it('keeps calendar modes in the main toolbar while the desktop tray is open', () => {
  render(<WeeklyScheduler weekDates={['2026-09-20','2026-09-21','2026-09-22','2026-09-23','2026-09-24','2026-09-25','2026-09-26']}
    items={[]} loading={false} error="" mode="placement" onModeChange={vi.fn()} onPreviousWeek={vi.fn()}
    onCurrentWeek={vi.fn()} onNextWeek={vi.fn()} onSelectItem={vi.fn()} onUpdatePlan={vi.fn()} />);

  const placementMode = screen.getByRole('button', { name: '시간 배치' });
  expect(placementMode.closest('.scheduler-main-toolbar')).toBeInTheDocument();
  expect(document.querySelector('.scheduler-tray .calendar-mode-tabs')).not.toBeInTheDocument();
});
