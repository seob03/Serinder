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

it('runs the same question on v3 and v4 with one comparison id and shows both results', async () => {
  const comparisonId = '8fcfcf31-cdb2-42c3-b851-3439fcac0c78';
  vi.spyOn(globalThis.crypto, 'randomUUID').mockReturnValue(comparisonId);
  fetchMock.mockImplementation((input: string | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith('/agent/threads')) {
      return Promise.resolve(new Response('[]', { status: 200 }));
    }
    if (url.endsWith('/agent/query')) {
      const body = JSON.parse(String(init?.body));
      return Promise.resolve(new Response(JSON.stringify({
        intent: 'planner_list', answer: `${body.engine} 비교 결과`, data: null,
        metadata: { graphVersion: body.engine, comparisonId: body.comparisonId },
        status: body.engine === 'v3' ? 'awaiting_approval' : 'completed',
        threadId: `${body.engine}-thread`,
      }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
    }
    throw new Error(`unexpected request: ${url}`);
  });

  render(<LangGraphAgentChat />);
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '내일 10시에 미팅 잡아줘' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'v3/v4 비교 실행' }));

  expect(await screen.findByText('v3 비교 결과')).toBeInTheDocument();
  expect(screen.getByText('v4 비교 결과')).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'v3 비교 결과' })).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'v4 비교 결과' })).toBeInTheDocument();
  expect(screen.getByText('승인 대기')).toBeInTheDocument();
  expect(screen.getByText('완료')).toBeInTheDocument();
  expect(screen.getByText('변경 요청은 비교 실행에서 승인할 수 없어요.')).toBeInTheDocument();
  expect(screen.queryByText('취소하려면 “취소”')).not.toBeInTheDocument();

  const queryBodies = fetchMock.mock.calls
    .filter(([url]) => String(url).endsWith('/agent/query'))
    .map(([, init]) => JSON.parse(String(init?.body)));
  expect(queryBodies).toHaveLength(2);
  expect(queryBodies).toEqual(expect.arrayContaining([
    { question: '내일 10시에 미팅 잡아줘', engine: 'v3', comparisonId },
    { question: '내일 10시에 미팅 잡아줘', engine: 'v4', comparisonId },
  ]));
});

it('keeps a reopened comparison mutation non-actionable', async () => {
  fetchMock.mockImplementation((input: string | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith('/agent/threads')) return Promise.resolve(new Response(JSON.stringify([{
      threadId: 'comparison-v3', title: '[v3] 미팅', messageCount: 2,
      createdAt: '2026-09-21T12:00:00+09:00', updatedAt: '2026-09-21T12:00:01+09:00',
    }]), { status: 200 }));
    if (url.endsWith('/agent/threads/comparison-v3/messages')) return Promise.resolve(new Response(JSON.stringify([
      { id: 'h1', threadId: 'comparison-v3', role: 'human', content: '미팅 잡아줘', createdAt: '2026-09-21T12:00:00+09:00' },
      { id: 'a1', threadId: 'comparison-v3', role: 'ai', content: '승인해 주세요.', createdAt: '2026-09-21T12:00:01+09:00', payload: {
        intent: 'todo_create', answer: '승인해 주세요.', status: 'awaiting_approval', threadId: 'comparison-v3',
        metadata: { graphVersion: 'v3', comparisonId: 'comparison-1', interruptId: 'i1', pendingKind: 'approval' },
      } },
    ]), { status: 200 }));
    if (url.endsWith('/agent/query')) throw new Error(`comparison room attempted query: ${String(init?.body)}`);
    throw new Error(`unexpected request: ${url}`);
  });

  render(<LangGraphAgentChat />);
  expect(await screen.findByText('승인해 주세요.')).toBeInTheDocument();
  expect(screen.getByText('변경 요청은 비교 실행에서 승인할 수 없어요.')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), { target: { value: '승인' } });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('비교 실행');
  expect(fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/agent/query'))).toHaveLength(0);
});

it('shows a settled engine error while the other comparison is still running', async () => {
  let finishV4!: (response: Response) => void;
  const pendingV4 = new Promise<Response>((resolve) => { finishV4 = resolve; });
  fetchMock.mockImplementation((input: string | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith('/agent/threads')) return Promise.resolve(new Response('[]', { status: 200 }));
    const body = JSON.parse(String(init?.body));
    if (body.engine === 'v4') return pendingV4;
    return Promise.resolve(new Response(JSON.stringify({
      intent: 'planner_list', answer: 'v3 실행 오류', data: null,
      metadata: { graphVersion: 'v3', comparisonId: body.comparisonId },
      status: 'error', threadId: 'v3-error-thread',
    }), { status: 200 }));
  });

  render(<LangGraphAgentChat />);
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), { target: { value: '비교 질문' } });
  fireEvent.click(screen.getByRole('button', { name: 'v3/v4 비교 실행' }));

  expect(await screen.findByText('v3 실행 오류')).toBeInTheDocument();
  expect(screen.getByText('오류')).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'v4 비교 결과' })).toHaveTextContent('비교 중…');

  finishV4(new Response(JSON.stringify({
    intent: 'planner_list', answer: 'v4 완료', data: null,
    metadata: { graphVersion: 'v4' }, status: 'completed', threadId: 'v4-thread',
  }), { status: 200 }));
  expect(await screen.findByText('v4 완료')).toBeInTheDocument();
});
