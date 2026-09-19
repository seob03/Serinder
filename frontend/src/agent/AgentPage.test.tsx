import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { AgentPage } from './AgentPage';

const fetchMock = vi.fn();
function deferred<T>() {
  let resolve!: (value: T | PromiseLike<T>) => void;
  const promise = new Promise<T>((resolvePromise) => {
    resolve = resolvePromise;
  });
  return { promise, resolve };
}


beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it('keeps the AI workspace focused on the chat', () => {
  render(<AgentPage />);

  expect(screen.queryByText('LANGGRAPH AGENT')).not.toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: 'Serinder AI', level: 1 })).not.toBeInTheDocument();
  expect(screen.queryByText('LangGraph Agent')).not.toBeInTheDocument();
  expect(screen.queryByText('실시간 조회')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Serinder AI 질문')).toBeInTheDocument();
  expect(document.querySelector('#agent-thread-sidebar-mount .agent-thread-sidebar')).toBeInTheDocument();
  expect(document.querySelector('.agent-chat > .agent-thread-sidebar')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '자료 질문' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '일정 Agent' })).not.toBeInTheDocument();
  expect(screen.queryByText('화면 구성용 목업')).not.toBeInTheDocument();
});

it('sends a question to LangGraph and renders notice results', async () => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({
    intent: 'composite_read',
    tool: null,
    answer: '저장된 공지 1개를 가져왔어요.',
    status: 'completed',
    data: { results: [{ tool: 'academic_list', status: 'succeeded', output: { candidates: [{
        id: 'notice-1',
        courseId: 'course-1',
        courseName: '소프트웨어공학',
        title: '중간고사 안내',
        body: '시험 범위를 확인하세요.',
        bodyHtml: null,
        author: '교수자',
        publishedAt: '2026-09-01T01:00:00Z',
        sourceUrl: 'https://example.com/notice-1',
      }] } }] },
    metadata: { graphVersion: 'v3' },
  }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<AgentPage />);
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '현재 공지 목록 보여줘' },
  });
  expect(screen.getByRole('button', { name: '질문 보내기' })).not.toHaveTextContent('질문 보내기');
  fireEvent.keyDown(screen.getByLabelText('Serinder AI 질문'), { key: 'Enter', code: 'Enter', charCode: 13 });

  expect(await screen.findByText('저장된 공지 1개를 가져왔어요.')).toBeInTheDocument();
  expect(document.querySelector('.agent-intent-label')).not.toBeInTheDocument();
  expect(screen.getByText('중간고사 안내')).toBeInTheDocument();
  expect(screen.getByText('소프트웨어공학')).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(fetchMock.mock.calls[0][0]).toBe('http://localhost:8200/agent/query');
  expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: 'POST', credentials: 'include' });
});

it('groups planner results into scheduled items and library todos', async () => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({
    intent: 'composite_read',
    tool: null,
    answer: '조회 기간 일정 1개와 미배치 항목 1개를 가져왔어요.',
    status: 'completed',
    data: { results: [{ tool: 'planner_query', status: 'succeeded', output: { plannerData: {
      scheduled: [{
        type: 'IMPORTED_EVENT',
        id: 'event-1',
        title: '알고리즘 수업',
        startsAt: '2026-09-01T01:00:00Z',
        endsAt: '2026-09-01T02:30:00Z',
        allDay: false,
        completed: false,
        courseName: '알고리즘',
      }],
      library: [{
        type: 'PERSONAL_TODO',
        id: 'todo-1',
        title: '과제 제출',
        startsAt: '2026-09-03T09:00:00Z',
        endsAt: null,
        allDay: true,
        completed: false,
        courseName: null,
      }],
      from: '2026-08-30T15:00:00Z',
      to: '2026-09-06T14:59:59.999999Z',
    } } }] },
    metadata: { graphVersion: 'v3' },
  }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<AgentPage />);
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '이번 주 시간표와 Todo 보여줘' },
  });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByText('조회 기간 일정 1개와 미배치 항목 1개를 가져왔어요.')).toBeInTheDocument();
  expect(screen.getByText('시간표 일정')).toBeInTheDocument();
  expect(screen.getByText('알고리즘 수업')).toBeInTheDocument();
  expect(screen.getByText('미배치 Todo')).toBeInTheDocument();
  expect(screen.getByText('과제 제출')).toBeInTheDocument();
});
it('shows the submitted question while the Agent response is pending', async () => {
  const pendingResponse = deferred<Response>();
  fetchMock.mockReturnValueOnce(pendingResponse.promise);

  render(<AgentPage />);
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '현재 공지 목록 보여줘' },
  });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(document.querySelector('.agent-user-message')).toHaveTextContent('현재 공지 목록 보여줘');
  expect(screen.getByRole('status')).toHaveTextContent('Agent가 자료를 확인하고 있어요');
  expect(screen.queryByText('나', { exact: true })).not.toBeInTheDocument();
  expect(screen.queryByText('질문', { exact: true })).not.toBeInTheDocument();
  expect(screen.queryByText('저장된 공지 1개를 가져왔어요.')).not.toBeInTheDocument();

  pendingResponse.resolve(new Response(JSON.stringify({
    intent: 'composite_read',
    tool: null,
    answer: '저장된 공지 1개를 가져왔어요.',
    status: 'completed',
    data: { results: [{ tool: 'academic_list', status: 'succeeded', output: { candidates: [] } }] },
    metadata: { graphVersion: 'v3' },
  }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  expect(await screen.findByText('저장된 공지 1개를 가져왔어요.')).toBeInTheDocument();
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
});

it('explains when the Agent server is unavailable', async () => {
  fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'));

  render(<AgentPage />);
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), {
    target: { value: '현재 공지 목록 보여줘' },
  });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Agent 서버에 연결하지 못했어요. Agent가 실행 중인지 확인해 주세요.',
  );
});
