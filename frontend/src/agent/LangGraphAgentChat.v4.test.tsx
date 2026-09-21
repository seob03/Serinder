import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { LangGraphAgentChat } from './LangGraphAgentChat';


const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  localStorage.clear();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockImplementation((input: string | URL) => {
    const url = String(input);
    if (url.endsWith('/agent/threads')) {
      return Promise.resolve(new Response('[]', { status: 200 }));
    }
    return Promise.resolve(new Response(JSON.stringify({
      intent: 'planner_list', answer: 'v4로 조회했어요.', data: null,
      metadata: { graphVersion: 'v4' }, status: 'completed', threadId: 'v4-thread',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

it('selects v4, starts a clean conversation, and sends the engine', async () => {
  render(<LangGraphAgentChat />);

  expect(screen.getByRole('radio', { name: 'v3' })).toBeChecked();
  fireEvent.click(screen.getByRole('radio', { name: 'v4' }));
  expect(screen.getByRole('radio', { name: 'v4' })).toBeChecked();
  expect(localStorage.getItem('serinder-agent-engine')).toBe('v4');

  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '이번 주 Todo 보여줘' },
  });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByText('v4로 조회했어요.')).toBeInTheDocument();
  await waitFor(() => {
    const queryCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/agent/query'));
    expect(JSON.parse(queryCall?.[1]?.body as string)).toEqual({
      question: '이번 주 Todo 보여줘', engine: 'v4',
    });
  });
  expect(screen.getByText('v4 엔진')).toBeInTheDocument();
});

it('shows the recorded v3 engine after reopening a saved conversation', async () => {
  fetchMock.mockImplementation((input: string | URL) => {
    const url = String(input);
    if (url.endsWith('/agent/threads')) {
      return Promise.resolve(new Response(JSON.stringify([{
        threadId: 'saved-v3', title: 'v3 테스트', messageCount: 2,
        createdAt: '2026-09-21T12:00:00+09:00', updatedAt: '2026-09-21T12:00:00+09:00',
      }]), { status: 200 }));
    }
    if (url.endsWith('/agent/threads/saved-v3/messages')) {
      return Promise.resolve(new Response(JSON.stringify([
        {
          id: 'human-1', threadId: 'saved-v3', role: 'human', content: '이번 주 Todo 보여줘',
          createdAt: '2026-09-21T12:00:00+09:00',
        },
        {
          id: 'ai-1', threadId: 'saved-v3', role: 'ai', content: 'v3 조회 결과',
          payload: {
            intent: 'planner_list', answer: 'v3 조회 결과', status: 'completed',
            metadata: { graphVersion: 'v3' }, threadId: 'saved-v3',
          },
          createdAt: '2026-09-21T12:00:01+09:00',
        },
      ]), { status: 200 }));
    }
    throw new Error(`unexpected request: ${url}`);
  });

  render(<LangGraphAgentChat />);

  expect(await screen.findByText('v3 조회 결과')).toBeInTheDocument();
  expect(screen.getByText('v3 엔진')).toBeInTheDocument();
});
