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
