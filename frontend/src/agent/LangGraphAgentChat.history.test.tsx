import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { LangGraphAgentChat } from './LangGraphAgentChat';


const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  localStorage.clear();
  localStorage.setItem('serinder-agent-engine', 'v4');
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

it('keeps restored answers attached to their original questions after a new reply arrives', async () => {
  fetchMock.mockImplementation((input: string | URL) => {
    const url = String(input);
    if (url.endsWith('/agent/threads')) {
      return Promise.resolve(new Response(JSON.stringify([{
        threadId: 'history-room', title: '복원 테스트', messageCount: 4,
        createdAt: '2026-09-25T00:00:00Z', updatedAt: '2026-09-25T00:00:04Z',
      }]), { status: 200 }));
    }
    if (url.endsWith('/agent/threads/history-room/messages')) {
      return Promise.resolve(new Response(JSON.stringify([
        { id: 'human-1', threadId: 'history-room', role: 'human', content: '첫 질문',
          createdAt: '2026-09-25T00:00:00Z' },
        { id: 'ai-1', threadId: 'history-room', role: 'ai', content: '첫 답변', payload: {
          intent: 'planner_list', answer: '첫 답변', status: 'completed',
          metadata: { graphVersion: 'v4' }, threadId: 'history-room',
        }, createdAt: '2026-09-25T00:00:01Z' },
        { id: 'human-2', threadId: 'history-room', role: 'human', content: '두 번째 질문',
          createdAt: '2026-09-25T00:00:02Z' },
        { id: 'ai-2', threadId: 'history-room', role: 'ai', content: '두 번째 답변', payload: {
          intent: 'planner_list', answer: '두 번째 답변', status: 'completed',
          metadata: { graphVersion: 'v4' }, threadId: 'history-room',
        }, createdAt: '2026-09-25T00:00:03Z' },
      ]), { status: 200 }));
    }
    if (url.endsWith('/agent/query')) {
      return Promise.resolve(new Response(JSON.stringify({
        intent: 'planner_list', answer: '새 답변', status: 'completed', data: null,
        metadata: { graphVersion: 'v4' }, threadId: 'history-room',
      }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
    }
    throw new Error(`unexpected request: ${url}`);
  });

  render(<LangGraphAgentChat />);

  expect(await screen.findByText('두 번째 답변')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '새 질문' },
  });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByText('새 답변')).toBeInTheDocument();
  expect(screen.getByText('첫 답변')).toBeInTheDocument();
  expect(screen.getByText('두 번째 답변')).toBeInTheDocument();
  expect(screen.getAllByText('새 답변')).toHaveLength(1);
});
