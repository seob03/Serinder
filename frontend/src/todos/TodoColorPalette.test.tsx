import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { TodoColorPalette } from './TodoColorPalette';

const palette = [
  { id: 'default-1', label: '기본 색상 1', color: '#7B2336', displayOrder: 0 },
  { id: 'default-2', label: '기본 색상 2', color: '#2563EB', displayOrder: 1 },
];

it('opens active colors in a two-column listbox without radio controls', () => {
  render(<TodoColorPalette palette={palette} value="#7B2336" name="todo-color"
    onChange={vi.fn()} />);

  fireEvent.click(screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' }));
  expect(screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' })
    .querySelector('.named-color-chevron svg')).toBeInTheDocument();
  const listbox = screen.getByRole('listbox', { name: '할 일 색상 선택' });
  expect(within(listbox).getAllByRole('option')).toHaveLength(2);
  expect(within(listbox).queryByRole('radio')).not.toBeInTheDocument();
  expect(within(listbox).getByRole('option', { name: '기본 색상 1 색상 선택' }))
    .toHaveAttribute('aria-selected', 'true');
});

it('keeps a deleted current color in the closed summary but excludes it from opened choices', () => {
  render(<TodoColorPalette palette={palette} value="#A855F7" name="todo-color"
    onChange={vi.fn()} />);

  const trigger = screen.getByRole('button', { name: '현재 색상 색상 선택 열기' });
  expect(trigger).toHaveTextContent('현재 색상');
  expect(trigger).toHaveTextContent('#A855F7');
  fireEvent.click(trigger);

  const listbox = screen.getByRole('listbox', { name: '할 일 색상 선택' });
  expect(within(listbox).queryByRole('option', { name: '현재 색상 색상 선택' }))
    .not.toBeInTheDocument();
  expect(within(listbox).getAllByRole('option')).toHaveLength(2);
});

it('selects the whole color card and closes the floating panel', () => {
  const onChange = vi.fn();
  render(<TodoColorPalette palette={palette} value="#7B2336" name="todo-color"
    onChange={onChange} />);

  fireEvent.click(screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' }));
  fireEvent.click(screen.getByRole('option', { name: '기본 색상 2 색상 선택' }));

  expect(onChange).toHaveBeenCalledWith('#2563EB');
  expect(screen.queryByRole('listbox', { name: '할 일 색상 선택' })).not.toBeInTheDocument();
});

it('closes the floating panel with Escape or an outside pointer', () => {
  render(<><TodoColorPalette palette={palette} value="#7B2336" name="todo-color"
    onChange={vi.fn()} /><button type="button">바깥</button></>);

  const trigger = screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' });
  fireEvent.click(trigger);
  fireEvent.keyDown(document, { key: 'Escape' });
  expect(screen.queryByRole('listbox', { name: '할 일 색상 선택' })).not.toBeInTheDocument();

  fireEvent.click(trigger);
  fireEvent.pointerDown(screen.getByRole('button', { name: '바깥' }));
  expect(screen.queryByRole('listbox', { name: '할 일 색상 선택' })).not.toBeInTheDocument();
});

it('keeps add and edit controls inside card-sized palette items', () => {
  render(<TodoColorPalette palette={palette} value="#7B2336" name="todo-color"
    onChange={vi.fn()} onAddColor={vi.fn()} onUpdateColor={vi.fn()} />);

  fireEvent.click(screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' }));
  fireEvent.click(screen.getByRole('button', { name: '색상 추가하기' }));

  expect(screen.getByRole('textbox', { name: '색상 이름' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '색상 추가하기' })).not.toBeInTheDocument();
  expect(screen.getAllByLabelText('색상 선택').length).toBeGreaterThanOrEqual(1);
  expect(screen.getByLabelText('색상 이름')).toHaveAttribute('placeholder', '예: 운영체제, 시험 준비');
  expect(screen.queryByLabelText('HEX 색상')).not.toBeInTheDocument();
  expect(document.querySelector('.named-color-editor-hex')).not.toBeInTheDocument();
  expect(screen.queryByText('색상 이름', { selector: 'label' })).not.toBeInTheDocument();
  expect(screen.queryByText('색상 선택', { selector: 'label' })).not.toBeInTheDocument();
  expect(screen.queryByText('HEX 색상', { selector: 'label' })).not.toBeInTheDocument();
});

it('recommends a fresh random color whenever the add card is opened', () => {
  const random = vi.spyOn(Math, 'random')
    .mockReturnValueOnce(0)
    .mockReturnValueOnce(0.75);
  render(<TodoColorPalette palette={palette} value="#7B2336" name="todo-color"
    onChange={vi.fn()} onAddColor={vi.fn()} />);

  fireEvent.click(screen.getByRole('button', { name: '기본 색상 1 색상 선택 열기' }));
  fireEvent.click(screen.getByRole('button', { name: '색상 추가하기' }));
  const first = document.querySelector<HTMLInputElement>('.named-color-picker input[type="color"]')?.value;
  expect(first).toBeTruthy();
  expect(first?.toUpperCase()).not.toBe('#7B2336');

  fireEvent.click(screen.getByRole('button', { name: '취소' }));
  fireEvent.click(screen.getByRole('button', { name: '색상 추가하기' }));
  const second = document.querySelector<HTMLInputElement>('.named-color-picker input[type="color"]')?.value;
  expect(second?.toUpperCase()).not.toBe(first?.toUpperCase());
  random.mockRestore();
});
