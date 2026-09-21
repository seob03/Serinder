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

it('forwards the explicitly selected graph engine', async () => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({
    intent: 'planner_list', answer: 'v4 결과', status: 'completed',
    metadata: { graphVersion: 'v4' }, threadId: 'thread-v4',
  }), { status: 200 }));

  await askSerinderAgent('이번 주 Todo 보여줘', { engine: 'v4' });

  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
    question: '이번 주 Todo 보여줘', engine: 'v4',
  });
});

it('forwards the comparison id used to group v3 and v4 runs', async () => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({
    intent: 'planner_list', answer: 'v3 결과', status: 'completed',
    metadata: { graphVersion: 'v3', comparisonId: 'comparison-1' },
  }), { status: 200 }));

  const controller = new AbortController();
  await askSerinderAgent('이번 주 Todo 보여줘', {
    engine: 'v3', comparisonId: 'comparison-1', signal: controller.signal,
  });

  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
    question: '이번 주 Todo 보여줘', engine: 'v3', comparisonId: 'comparison-1',
  });
  expect(fetchMock.mock.calls[0][1].signal).toBe(controller.signal);
});

it.each([
  { fields: { title: '과제', duration: 30 } }, { selection: 2 }, { approved: true },
  { approved: false }, { cancel: true }, { intentChange: '공지 보여줘' }, { text: '내일로 해줘' },
  { requery: '새 검색어' },
])('preserves the typed v3 resume envelope %j', async (reply) => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({
    intent: 'composite_read', answer: '과제 생성은 완료했지만 배치는 실패했어요.',
    status: 'error', metadata: { graphVersion: 'v3', executionStatus: 'partial' },
  }), { status: 200 }));
  const resume = { interruptId: 'interrupt-2', ...reply };
  const result = await askSerinderAgent('답변', { threadId: 'v3-room', resume });
  expect(JSON.parse(fetchMock.mock.calls[0][1].body).resume).toEqual(resume);
  expect(result.status).toBe('error');
  expect(result.answer).toContain('생성은 완료');
  expect(result.metadata.executionStatus).toBe('partial');
});

it.each([undefined, null, 'satisfied'])('rejects v3 responses without a valid public status: %s', async (status) => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({
    intent: 'composite_read', answer: '확인 필요', metadata: { graphVersion: 'v3' }, status,
  }), { status: 200 }));
  await expect(askSerinderAgent('질문')).rejects.toMatchObject({ code: 'INVALID_RESPONSE' });
});
