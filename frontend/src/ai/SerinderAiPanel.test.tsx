import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { askSerinderAi } from '../api/ai';
import { SerinderAiPanel } from './SerinderAiPanel';

vi.mock('../api/ai', () => ({
  askSerinderAi: vi.fn(),
}));

const ask = vi.mocked(askSerinderAi);

beforeEach(() => {
  ask.mockReset();
});

it('asks a read-only question and renders server-provided sources', async () => {
  ask.mockResolvedValue({
    answer: 'PDF와 소스 코드를 제출해야 해요.',
    sources: [{
      courseName: '운영체제',
      title: '과제 2 안내',
      url: 'https://ecampus.sejong.ac.kr/mod/assign/view.php?id=123',
    }],
  });
  render(<SerinderAiPanel onClose={vi.fn()} />);

  const submit = screen.getByRole('button', { name: '질문 보내기' });
  expect(submit).toBeDisabled();
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '과제 제출 형식이 뭐야?' },
  });
  fireEvent.click(submit);

  expect(submit).toBeDisabled();
  expect(await screen.findByText('PDF와 소스 코드를 제출해야 해요.')).toBeInTheDocument();
  expect(ask).toHaveBeenCalledWith('과제 제출 형식이 뭐야?');
  const source = screen.getByRole('link', { name: /운영체제.*과제 2 안내/ });
  expect(source).toHaveAttribute(
    'href',
    'https://ecampus.sejong.ac.kr/mod/assign/view.php?id=123',
  );
  expect(source).toHaveAttribute('target', '_blank');
  expect(source).toHaveAttribute('rel', expect.stringContaining('noopener'));
  expect(screen.queryByRole('button', { name: /일정.*생성|Todo.*생성/ })).not.toBeInTheDocument();
});

it('renders the fixed no-result answer without source cards', async () => {
  ask.mockResolvedValue({
    answer: '저장된 자료에서 답을 찾지 못했어요.',
    sources: [],
  });
  render(<SerinderAiPanel onClose={vi.fn()} />);

  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '관련 없는 질문' },
  });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByText('저장된 자료에서 답을 찾지 못했어요.')).toBeInTheDocument();
  expect(screen.queryByRole('list', { name: '답변 출처' })).not.toBeInTheDocument();
});

it('shows a retryable request error and closes on demand', async () => {
  const onClose = vi.fn();
  ask.mockRejectedValueOnce(new Error('network failure'));
  render(<SerinderAiPanel onClose={onClose} />);

  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '다시 물어볼 질문' },
  });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByRole('alert')).toHaveTextContent(
    '답변을 가져오지 못했습니다. 다시 시도해 주세요.',
  );
  await waitFor(() => expect(
    screen.getByRole('button', { name: '질문 보내기' }),
  ).toBeEnabled());

  fireEvent.click(screen.getByRole('button', { name: 'Serinder AI 닫기' }));
  expect(onClose).toHaveBeenCalledTimes(1);
});
