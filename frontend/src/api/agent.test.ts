import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { askSerinderAgent } from './agent';


const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it('forwards a conversation thread and HITL resume value', async () => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({
    intent: 'todo_create',
    tool: 'todo_mutation',
    answer: '승인해 주세요.',
    data: null,
    metadata: {},
    status: 'awaiting_approval',
    threadId: 'thread-1',
    pendingQuestion: '승인해 주세요.',
  }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  const response = await askSerinderAgent('복습 Todo 추가해줘', {
    threadId: 'thread-1',
    resume: { approved: true },
  });

  expect(response.threadId).toBe('thread-1');
  expect(response.status).toBe('awaiting_approval');
  expect(fetchMock.mock.calls[0][1]).toMatchObject({
    method: 'POST',
    credentials: 'include',
    body: JSON.stringify({
      question: '복습 Todo 추가해줘',
      threadId: 'thread-1',
      resume: { approved: true },
    }),
  });
});
