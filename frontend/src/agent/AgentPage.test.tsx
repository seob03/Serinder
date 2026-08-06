import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { askSerinderAi } from '../api/ai';
import { AgentPage } from './AgentPage';

vi.mock('../api/ai', () => ({
  askSerinderAi: vi.fn(),
}));

const ask = vi.mocked(askSerinderAi);

beforeEach(() => ask.mockReset());

it('keeps the existing read-only RAG question flow in a wide workspace', async () => {
  ask.mockResolvedValue({ answer: '11월 30일까지 온라인으로 이수해야 해요.', sources: [] });
  render(<AgentPage />);

  expect(screen.getByRole('heading', { name: 'Serinder AI', level: 1 })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '폭력예방교육 이수 기한 알려줘' },
  });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByText('11월 30일까지 온라인으로 이수해야 해요.')).toBeInTheDocument();
  expect(ask).toHaveBeenCalledWith('폭력예방교육 이수 기한 알려줘');
});

it('builds a non-executing Agent preview from selected mock courses', () => {
  render(<AgentPage />);

  const modes = within(screen.getByRole('navigation', { name: 'AI 작업 방식' }));
  fireEvent.click(modes.getByRole('button', { name: '일정 Agent' }));

  expect(screen.getByText('화면 구성용 목업')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('checkbox', { name: '운영체제' }));
  fireEvent.click(screen.getByRole('checkbox', { name: '소프트웨어공학' }));
  fireEvent.change(screen.getByLabelText('Agent에게 요청할 내용'), {
    target: { value: '다음 주 과제 준비 순서를 정리해줘' },
  });
  fireEvent.click(screen.getByRole('button', { name: '계획 미리보기' }));

  const preview = screen.getByRole('region', { name: 'Agent 계획 미리보기' });
  expect(within(preview).getByText('운영체제, 소프트웨어공학')).toBeInTheDocument();
  expect(within(preview).getByText('다음 주 과제 준비 순서를 정리해줘')).toBeInTheDocument();
  expect(within(preview).getByText('실행하지 않는 미리보기')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /일정에 적용|Todo 생성/ })).not.toBeInTheDocument();
});
