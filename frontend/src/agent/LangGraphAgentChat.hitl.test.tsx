import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { LangGraphAgentChat } from './LangGraphAgentChat';


const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  window.localStorage.clear();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it('resumes an approval in the same thread when the user answers', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'composite_read',
      tool: null,
      answer: '승인 또는 취소를 입력해 주세요.',
      data: null,
      metadata: { graphVersion: 'v3', interruptId: 'approval-id', pendingKind: 'approval' },
      status: 'awaiting_approval',
      threadId: 'thread-1',
      pendingQuestion: '승인 또는 취소를 입력해 주세요.',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'composite_read',
      tool: null,
      answer: '변경사항을 적용했어요.',
      data: null,
      metadata: { graphVersion: 'v3' },
      status: 'completed',
      threadId: 'thread-1',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<LangGraphAgentChat />);
  const input = screen.getByLabelText('Serinder AI 질문');
  fireEvent.change(input, { target: { value: '복습 Todo 추가해줘' } });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));
  expect(await screen.findByText('승인 또는 취소를 입력해 주세요.')).toBeInTheDocument();

  fireEvent.change(input, { target: { value: '승인' } });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));
  expect(await screen.findByText('변경사항을 적용했어요.')).toBeInTheDocument();
  expect(fetchMock.mock.calls[1][1]).toMatchObject({
    body: JSON.stringify({ question: '승인', threadId: 'thread-1', resume: { interruptId: 'approval-id', approved: true } }),
  });
});

it('renders approval as approve and cancel buttons and resumes from the approve button', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'todo_create',
      tool: null,
      answer: '다음 변경을 승인하시겠어요? 장보기',
      data: null,
      metadata: { graphVersion: 'v4', interruptId: 'approval-id', pendingKind: 'approval' },
      status: 'awaiting_approval',
      threadId: 'thread-approval-buttons',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'todo_create',
      tool: null,
      answer: 'Todo를 만들었어요.',
      data: null,
      metadata: { graphVersion: 'v4' },
      status: 'completed',
      threadId: 'thread-approval-buttons',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<LangGraphAgentChat />);
  const input = screen.getByLabelText('Serinder AI 질문');
  fireEvent.change(input, { target: { value: '장보기 Todo 만들어줘' } });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByRole('button', { name: '승인' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '취소' })).toBeInTheDocument();
  expect(screen.queryByText(/요청 변경/)).not.toBeInTheDocument();
  expect(screen.queryByText(/취소하려면/)).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: '승인' }));

  expect(await screen.findByText('Todo를 만들었어요.')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
    question: '승인',
    threadId: 'thread-approval-buttons',
    resume: { interruptId: 'approval-id', approved: true },
  });
});

it('resumes an approval cancellation from the cancel button', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'todo_create',
      tool: null,
      answer: '다음 변경을 승인하시겠어요? 장보기',
      data: null,
      metadata: { graphVersion: 'v4', interruptId: 'approval-id', pendingKind: 'approval' },
      status: 'awaiting_approval',
      threadId: 'thread-approval-cancel',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'todo_create',
      tool: null,
      answer: '변경을 취소했어요.',
      data: null,
      metadata: { graphVersion: 'v4' },
      status: 'cancelled',
      threadId: 'thread-approval-cancel',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<LangGraphAgentChat />);
  const input = screen.getByLabelText('Serinder AI 질문');
  fireEvent.change(input, { target: { value: '장보기 Todo 만들어줘' } });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));
  fireEvent.click(await screen.findByRole('button', { name: '취소' }));

  expect(await screen.findByText('변경을 취소했어요.')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
    question: '취소',
    threadId: 'thread-approval-cancel',
    resume: { interruptId: 'approval-id', cancel: true },
  });
});

it('renders Todo candidates and resumes with the selected choice', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'composite_read',
      tool: null,
      answer: '수정하거나 삭제할 Todo를 선택해 주세요.',
      data: null,
      metadata: {
        selectionType: 'todo',
        graphVersion: 'v3', interruptId: 'selection-id', pendingKind: 'selection',
        candidates: [
          { choice: 1, title: '운영체제 과제1', courseName: '운영체제', scheduledDate: '2026-09-10', location: '보관함' },
          { choice: 2, title: '운영체제 과제2', courseName: '운영체제', scheduledDate: '2026-09-11', location: '시간표' },
        ],
      },
      status: 'needs_input',
      threadId: 'thread-selection',
      pendingQuestion: '수정하거나 삭제할 Todo를 선택해 주세요.',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'composite_read',
      tool: null,
      answer: '다음 변경을 적용할까요?',
      data: null,
      metadata: { graphVersion: 'v3', interruptId: 'approval-id', pendingKind: 'approval' },
      status: 'awaiting_approval',
      threadId: 'thread-selection',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<LangGraphAgentChat />);
  const input = screen.getByLabelText('Serinder AI 질문');
  fireEvent.change(input, { target: { value: '운영체제 과제 삭제해줘' } });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByRole('button', { name: /운영체제 과제1/ })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: /운영체제 과제1/ }));
  expect(await screen.findByText('다음 변경을 적용할까요?')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
    question: '1번',
    threadId: 'thread-selection',
    resume: { interruptId: 'selection-id', selection: 1 },
  });
});

it('renders a guided form for missing fields and resumes with submitted values', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'composite_read',
      tool: null,
      answer: '날짜, 시작 시각, 소요 시간을 입력해 주세요.',
      data: null,
      metadata: {
        graphVersion: 'v3', interruptId: 'fields-id', pendingKind: 'fields', missingFields: ['date', 'start', 'duration'],
        inputSchema: {
          type: 'fields',
          fields: [
            { name: 'date', label: '날짜', type: 'date', placeholder: '예: 내일', required: true },
            { name: 'start', label: '시작 시각', type: 'time', placeholder: '예: 오전 10시', required: true },
            { name: 'duration', label: '소요 시간(분)', type: 'number', defaultValue: 60, min: 30, step: 30, required: true },
          ],
        },
      },
      status: 'needs_input',
      threadId: 'thread-fields',
      pendingQuestion: '날짜, 시작 시각, 소요 시간을 입력해 주세요.',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'composite_read',
      tool: null,
      answer: '다음 변경을 적용할까요?',
      data: null,
      metadata: { graphVersion: 'v3', interruptId: 'approval-id', pendingKind: 'approval' },
      status: 'awaiting_approval',
      threadId: 'thread-fields',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<LangGraphAgentChat />);
  const input = screen.getByLabelText('Serinder AI 질문');
  fireEvent.change(input, { target: { value: '회의 일정 추가해줘' } });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByLabelText('날짜')).toBeInTheDocument();
  expect(screen.getByPlaceholderText('예: 내일')).toBeInTheDocument();
  expect(screen.getByDisplayValue('60')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('날짜'), { target: { value: '2026-09-04' } });
  fireEvent.change(screen.getByLabelText('시작 시각'), { target: { value: '10:00' } });
  fireEvent.click(screen.getByRole('button', { name: '입력 완료' }));

  expect(await screen.findByText('다음 변경을 적용할까요?')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
    question: '날짜: 2026-09-04, 시작 시각: 10:00, 소요 시간(분): 60',
    threadId: 'thread-fields',
    resume: { interruptId: 'fields-id', text: '날짜: 2026-09-04, 시작 시각: 10:00, 소요 시간(분): 60' },
  });
});

it('restores a selected room with its persisted human and AI messages', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify([{
      threadId: 'thread-history',
      title: '공지 기록',
      createdAt: '2026-09-05T00:00:00Z',
      updatedAt: '2026-09-05T00:01:00Z',
      messageCount: 2,
    }]), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify([
      {
        id: 'human-1',
        threadId: 'thread-history',
        role: 'human',
        content: '지난 공지 보여줘',
        createdAt: '2026-09-05T00:00:00Z',
      },
      {
        id: 'ai-1',
        threadId: 'thread-history',
        role: 'ai',
        content: '공지 1개를 찾았어요.',
        payload: {
          intent: 'composite_read',
          tool: null,
          answer: '공지 1개를 찾았어요.',
          data: { results: [{ tool: 'academic_list', status: 'succeeded', output: { candidates: [] } }] },
          metadata: { graphVersion: 'v3' },
          status: 'completed',
        },
        createdAt: '2026-09-05T00:00:01Z',
      },
    ]), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<LangGraphAgentChat />);

  expect(await screen.findByText('지난 공지 보여줘')).toBeInTheDocument();
  expect(screen.getByText('공지 1개를 찾았어요.')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '공지 기록' })).toBeInTheDocument();
  expect(fetchMock.mock.calls[1][0]).toContain('/agent/threads/thread-history/messages');
});

it('renders deadline and schedule-analysis result lists returned by the Agent', async () => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({
    intent: 'composite_read',
    tool: null,
    answer: '마감 일정 2개를 정리했어요.',
    data: { results: [{ tool: 'deadline_summary', status: 'succeeded', output: {
        deadlines: [
          { id: 'todo-1', title: '운영체제 과제', deadline: '2026-09-04T23:59:00+09:00' },
          { id: 'todo-2', title: '과제 복습', deadline: '2026-09-06T23:59:00+09:00' },
        ],
    } }] },
    metadata: { graphVersion: 'v3' }, status: 'completed', threadId: 'thread-result',
  }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<LangGraphAgentChat />);
  const input = screen.getByLabelText('Serinder AI 질문');
  fireEvent.change(input, { target: { value: '마감 순서로 보여줘' } });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));

  expect(await screen.findByRole('region', { name: '마감 일정' })).toBeInTheDocument();
  expect(screen.getByText('운영체제 과제')).toBeInTheDocument();
  expect(screen.getByText('과제 복습')).toBeInTheDocument();
});

it('shows room actions in the beige sidebar and renames a room', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify([{
      threadId: 'thread-room', title: '이번 주 계획',
      createdAt: '2026-09-05T00:00:00Z', updatedAt: '2026-09-05T00:01:00Z', messageCount: 0,
    }]), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify({
      threadId: 'thread-room', title: '시험 계획',
      createdAt: '2026-09-05T00:00:00Z', updatedAt: '2026-09-05T00:02:00Z', messageCount: 0,
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<LangGraphAgentChat />);
  expect(await screen.findByRole('button', { name: '이번 주 계획' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '이번 주 계획 메뉴' }));
  fireEvent.click(screen.getByRole('menuitem', { name: '이름 수정' }));
  fireEvent.change(screen.getByRole('textbox', { name: '채팅방 이름' }), { target: { value: '시험 계획' } });
  fireEvent.click(screen.getByRole('button', { name: '저장' }));

  expect(await screen.findByRole('button', { name: '시험 계획' })).toBeInTheDocument();
  expect(fetchMock.mock.calls[2][0]).toContain('/agent/threads/thread-room');
  expect(fetchMock.mock.calls[2][1]).toMatchObject({ method: 'PATCH' });
});

function v3Response(pendingKind: string, metadata: Record<string, unknown> = {}) {
  return {
    intent: 'composite_read', tool: null, data: null, answer: `${pendingKind} 요청`,
    status: pendingKind === 'approval' ? 'awaiting_approval' : 'needs_input', threadId: 'v3-room',
    metadata: { graphVersion: 'v3', interruptId: `${pendingKind}-id`, pendingKind, ...metadata },
  };
}

function queueResponses(...responses: unknown[]) {
  for (const response of responses) {
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify(response), { status: 200 }));
  }
}

function deferredResponse() {
  let resolve!: (response: Response) => void;
  const promise = new Promise<Response>((done) => { resolve = done; });
  return {
    promise,
    async respond(body: unknown) {
      await act(async () => { resolve(new Response(JSON.stringify(body), { status: 200 })); });
    },
  };
}

function roomHistory(threadId: string, response: unknown) {
  return [
    { id: `${threadId}-human`, threadId, role: 'human', content: `${threadId} 요청`, createdAt: '2026-09-17' },
    { id: `${threadId}-ai`, threadId, role: 'ai', content: '후보 선택', payload: response, createdAt: '2026-09-17' },
  ];
}

function sendText(text: string) {
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }));
}

it('collects atomic clarification as text without approval', async () => {
  queueResponses(
    { intent: 'unsupported', answer: '언제로 옮길까요?', status: 'needs_input', threadId: 'atomic-room',
      metadata: { graphVersion: 'v4', pendingKind: 'fields', interruptId: 'clarify-1',
        inputSchema: { type: 'fields', fields: [{ name: 'interpretation_answer', label: '추가 설명', type: 'textarea' }] } } },
    { intent: 'schedule_mutation', answer: '다음 변경을 승인하시겠어요?', status: 'awaiting_approval', threadId: 'atomic-room',
      metadata: { graphVersion: 'v4', pendingKind: 'approval', interruptId: 'approval-2' } },
  );
  render(<LangGraphAgentChat />);
  fireEvent.click(screen.getByRole('radio', { name: 'v4' }));
  sendText('컴네 복습 옮겨줘');
  fireEvent.change(await screen.findByLabelText('추가 설명'), { target: { value: '24일 오전 10시' } });
  expect(screen.queryByRole('button', { name: '승인' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '입력 완료' }));
  expect(await screen.findByRole('button', { name: '승인' })).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({
    interruptId: 'clarify-1', fields: { interpretation_answer: '24일 오전 10시' },
  });
});

it('treats the composer as a new v4 request while clarification is pending', async () => {
  queueResponses(
    { intent: 'unsupported', answer: '무엇을 변경할까요?', status: 'needs_input', threadId: 'atomic-room',
      metadata: { graphVersion: 'v4', pendingKind: 'fields', interruptId: 'clarify-1',
        inputSchema: { type: 'fields', fields: [{ name: 'interpretation_answer', label: '추가 설명', type: 'textarea' }] } } },
    { intent: 'planner_list', answer: 'Todo 목록입니다.', status: 'completed', threadId: 'atomic-room',
      metadata: { graphVersion: 'v4' } },
  );
  render(<LangGraphAgentChat />);
  fireEvent.click(screen.getByRole('radio', { name: 'v4' }));
  sendText('미팅 좀 정리해줘');
  expect(await screen.findByLabelText('추가 설명')).toBeInTheDocument();
  sendText('이번 주 Todo 보여줘');
  expect(await screen.findByText('Todo 목록입니다.')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
    question: '이번 주 Todo 보여줘', threadId: 'atomic-room', engine: 'v4',
  });
});

it('keeps scope confirmation separate from write approval and sends a new question without resume', async () => {
  queueResponses(
    { intent: 'unsupported', answer: '장보기만 진행할까요?', status: 'needs_input', threadId: 'atomic-room',
      metadata: { graphVersion: 'v4', pendingKind: 'fields', interruptId: 'scope-1',
        inputSchema: { type: 'fields', fields: [{ name: 'supported_only', label: '가능한 부분만 진행',
          type: 'select', options: ['예', '아니오'] }] } } },
    { intent: 'todo_create', answer: '다음 변경을 승인하시겠어요? 장보기', status: 'awaiting_approval', threadId: 'atomic-room',
      metadata: { graphVersion: 'v4', pendingKind: 'approval', interruptId: 'approval-2' } },
    { intent: 'todo_create', answer: 'Todo를 만들었어요.', status: 'completed', threadId: 'atomic-room',
      metadata: { graphVersion: 'v4' } },
    { intent: 'planner_list', answer: 'Todo 1개를 찾았어요.', status: 'completed', threadId: 'atomic-room',
      metadata: { graphVersion: 'v4' } },
  );
  render(<LangGraphAgentChat />);
  fireEvent.click(screen.getByRole('radio', { name: 'v4' }));
  sendText('장보기 Todo 만들고 갈비탕 메뉴 알려줘');
  const choice = await screen.findByLabelText('가능한 부분만 진행');
  expect(choice.tagName).toBe('SELECT');
  expect(screen.queryByRole('button', { name: '승인' })).not.toBeInTheDocument();
  fireEvent.change(choice, { target: { value: '예' } });
  fireEvent.click(screen.getByRole('button', { name: '입력 완료' }));
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({
    interruptId: 'scope-1', fields: { supported_only: '예' },
  });
  fireEvent.click(await screen.findByRole('button', { name: '승인' }));
  expect(JSON.parse(fetchMock.mock.calls[2][1].body).resume).toEqual({
    interruptId: 'approval-2', approved: true,
  });
  expect(await screen.findByText('Todo를 만들었어요.')).toBeInTheDocument();
  sendText('이번 주 Todo 보여줘');
  expect(await screen.findByText('Todo 1개를 찾았어요.')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[3][1].body)).toEqual({
    question: '이번 주 Todo 보여줘', threadId: 'atomic-room', engine: 'v4',
  });
});

it.each(['todo', 'notice'])('resumes v3 %s selection, fields, approval and shows a partial result', async (selectionType) => {
  queueResponses(
    v3Response('selection', { selectionType, candidates: [{ choice: 1, title: '운영체제 과제' }] }),
    v3Response('fields', { inputSchema: { type: 'fields', fields: [
      { name: 'duration', label: '소요 시간', type: 'number', defaultValue: 30 },
    ] } }),
    v3Response('approval'),
    { intent: 'composite_read', answer: '과제 생성 완료, 시간표 배치는 실패했습니다.', status: 'error',
      threadId: 'v3-room', metadata: { graphVersion: 'v3', executionStatus: 'partial' } },
  );
  render(<LangGraphAgentChat />);
  sendText('과제를 만들고 배치해줘');
  fireEvent.click(await screen.findByRole('button', { name: /운영체제 과제/ }));
  expect(await screen.findByLabelText('소요 시간')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({ interruptId: 'selection-id', selection: 1 });
  fireEvent.click(screen.getByRole('button', { name: '입력 완료' }));
  expect(await screen.findByText('approval 요청')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[2][1].body).resume).toEqual({ interruptId: 'fields-id', fields: { duration: 30 } });
  sendText('승인');
  expect(await screen.findByRole('alert')).toHaveTextContent('과제 생성 완료, 시간표 배치는 실패했습니다.');
  expect(JSON.parse(fetchMock.mock.calls[3][1].body).resume).toEqual({ interruptId: 'approval-id', approved: true });
});

it('shows the public schedule and completion fields that distinguish v3 Todo candidates', async () => {
  queueResponses(v3Response('selection', { selectionType: 'todo', candidates: [{
    choice: 1, title: '과제 복습', courseName: '운영체제', location: '시간표',
    scheduledDate: '2026-09-09', startsAt: '2026-09-09T10:00:00+09:00',
    endsAt: '2026-09-09T11:00:00+09:00', completed: false,
  }] }));
  render(<LangGraphAgentChat />);
  sendText('과제 복습을 옮겨줘');

  const picker = await screen.findByRole('region', { name: 'Todo 선택지' });
  const choice = within(picker).getByRole('button', { name: /과제 복습/ });
  expect(choice).toHaveTextContent('시간표');
  expect(choice).toHaveTextContent('2026');
  expect(choice).toHaveTextContent('10:00–11:00');
  expect(choice).toHaveTextContent('미완료');
});

it.each([
  ['fields', '내일로 해줘', { text: '내일로 해줘' }],
  ['selection', '2번', { selection: 2 }],
  ['selection', '해당 없음', { text: '해당 없음' }],
  ['approval', '거절', { approved: false }],
  ['approval', '취소', { cancel: true }],
  ['fields', '요청 변경: 공지 보여줘', { intentChange: '공지 보여줘' }],
] as const)('sends v3 %s input as a typed envelope: %s', async (kind, text, expected) => {
  queueResponses(v3Response(kind), { intent: 'composite_read', answer: '응답 수신', status: 'cancelled',
    threadId: 'v3-room', metadata: { graphVersion: 'v3' } });
  render(<LangGraphAgentChat />);
  sendText('작업 요청');
  expect(await screen.findByText(`${kind} 요청`)).toBeInTheDocument();
  sendText(text);
  expect(await screen.findByText('응답 수신')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({ interruptId: `${kind}-id`, ...expected });
});

it('does not submit a v3 follow-up with a missing interrupt ID', async () => {
  queueResponses(v3Response('approval', { interruptId: undefined }));
  render(<LangGraphAgentChat />);
  sendText('작업 요청');
  expect(await screen.findByText('approval 요청')).toBeInTheDocument();
  sendText('승인');
  expect(await screen.findByRole('alert')).toHaveTextContent('입력 요청 식별자');
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

it('retires an older fields form without rebinding it to the current interrupt', async () => {
  const schema = { type: 'fields', fields: [{ name: 'title', label: '제목', type: 'text', defaultValue: '과제' }] };
  queueResponses(v3Response('fields', { inputSchema: schema }), v3Response('approval'));
  render(<LangGraphAgentChat />);
  sendText('작업 요청');
  fireEvent.click(await screen.findByRole('button', { name: '입력 완료' }));
  expect(await screen.findByText('approval 요청')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({ interruptId: 'fields-id', fields: { title: '과제' } });
  // A synthetic submit bypasses the disabled button: dispatch must guard too.
  fireEvent.submit(screen.getByRole('form', { name: '필수 정보 입력' }));
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(screen.getByRole('button', { name: '입력 완료' })).toBeDisabled();
  expect(screen.getByLabelText('제목')).toBeDisabled();
});

it.each([true, false])('restores v3 history without inventing completed status (has status: %s)', async (hasStatus) => {
  const response = { ...v3Response('approval'), status: hasStatus ? 'error' : undefined,
    answer: '생성 완료, 배치 결과 확인 필요' };
  queueResponses([{ threadId: 'v3-room', title: 'v3 기록', graphVersion: 'v3',
    createdAt: '2026-09-17', updatedAt: '2026-09-17', messageCount: 2 }], [
    { id: 'h', threadId: 'v3-room', role: 'human', content: '작업 요청', createdAt: '2026-09-17' },
    { id: 'a', threadId: 'v3-room', role: 'ai', content: response.answer, payload: response, createdAt: '2026-09-17' },
  ]);
  render(<LangGraphAgentChat />);
  expect(await screen.findByRole('alert')).toHaveTextContent('생성 완료, 배치 결과 확인 필요');
});

it.each([
  ['todo', [{ choice: 1, title: '기존 과제' }]],
  ['notice', [{ choice: 1, title: '기존 공지' }]],
  ['todo', []],
])('requeries v3 %s candidates using the interrupt ID and a new search term', async (selectionType, candidates) => {
  queueResponses(
    v3Response('selection', { selectionType, candidates, allowRequery: true }),
    { ...v3Response('selection', { selectionType, candidates: [{ choice: 1, title: '다른 과제' }],
      allowRequery: true, interruptId: 'new-selection-id' }), answer: '새 검색 결과' },
    v3Response('approval'),
  );
  render(<LangGraphAgentChat />);
  sendText('과제 찾아줘');
  fireEvent.click(await screen.findByRole('button', { name: '해당 없음/다시 검색' }));
  const requeryForm = within(screen.getByRole('form', { name: '후보 다시 검색' }));
  expect(requeryForm.getByRole('button', { name: '검색' })).toBeDisabled();
  fireEvent.change(requeryForm.getByRole('textbox', { name: '새 검색어' }), { target: { value: '  ' } });
  expect(requeryForm.getByRole('button', { name: '검색' })).toBeDisabled();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  fireEvent.change(requeryForm.getByRole('textbox', { name: '새 검색어' }), { target: { value: '  새 검색어  ' } });
  fireEvent.click(requeryForm.getByRole('button', { name: '검색' }));
  expect(await screen.findByText('새 검색 결과')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
    question: '새 검색어', threadId: 'v3-room', resume: { interruptId: 'selection-id', requery: '새 검색어' },
  });
  fireEvent.click(screen.getByRole('button', { name: /다른 과제/ }));
  expect(await screen.findByText('approval 요청')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[2][1].body).resume).toEqual({ interruptId: 'new-selection-id', selection: 1 });
});

it.each([
  { graphVersion: 'v3', allowRequery: false },
  { graphVersion: 'v3' },
])('only exposes requery when the v3 selection allows it: %j', async (metadata) => {
  queueResponses(v3Response('selection', { selectionType: 'todo',
    candidates: [{ choice: 1, title: '기존 과제' }], ...metadata }));
  render(<LangGraphAgentChat />);
  sendText('과제 찾아줘');
  expect(await screen.findByRole('button', { name: /기존 과제/ })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '해당 없음/다시 검색' })).not.toBeInTheDocument();
});

it('retires an open requery form after selection advances the interrupt', async () => {
  queueResponses(
    v3Response('selection', { selectionType: 'todo', candidates: [{ choice: 1, title: '기존 과제' }], allowRequery: true }),
    v3Response('approval'),
  );
  render(<LangGraphAgentChat />);
  sendText('과제 찾아줘');
  fireEvent.click(await screen.findByRole('button', { name: '해당 없음/다시 검색' }));
  fireEvent.change(screen.getByRole('textbox', { name: '새 검색어' }), { target: { value: '다른 과제' } });
  fireEvent.click(screen.getByRole('button', { name: /기존 과제/ }));
  expect(await screen.findByText('approval 요청')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({ interruptId: 'selection-id', selection: 1 });
  fireEvent.submit(screen.getByRole('form', { name: '후보 다시 검색' }));
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(screen.getByRole('button', { name: '검색' })).toBeDisabled();
  expect(screen.getByRole('button', { name: /기존 과제/ })).toBeDisabled();
  expect(screen.getByRole('button', { name: '해당 없음/다시 검색' })).toBeDisabled();
  expect(screen.getByRole('textbox', { name: '새 검색어' })).toBeDisabled();
});

it('blocks duplicate requery dispatch before a pending render and disables its controls', async () => {
  const pending = deferredResponse();
  queueResponses(v3Response('selection', { selectionType: 'todo',
    candidates: [{ choice: 1, title: '기존 과제' }], allowRequery: true }));
  fetchMock.mockReturnValueOnce(pending.promise);
  render(<LangGraphAgentChat />);
  sendText('과제 찾아줘');
  fireEvent.click(await screen.findByRole('button', { name: '해당 없음/다시 검색' }));
  fireEvent.change(screen.getByRole('textbox', { name: '새 검색어' }), { target: { value: '다른 과제' } });
  const form = screen.getByRole('form', { name: '후보 다시 검색' });
  act(() => {
    fireEvent.submit(form);
    fireEvent.submit(form);
  });
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(screen.getByRole('button', { name: '검색' })).toBeDisabled();
  expect(screen.getByRole('button', { name: /기존 과제/ })).toBeDisabled();
  expect(screen.getByRole('textbox', { name: '새 검색어' })).toBeDisabled();
  fireEvent.submit(form);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({ interruptId: 'selection-id', requery: '다른 과제' });
  await pending.respond(v3Response('approval'));
  expect(screen.getByText('approval 요청')).toBeInTheDocument();
});

it.each(['old-first', 'history-first'])('keeps room B controls and response ownership after switching from pending A (%s)', async (order) => {
  const oldReply = deferredResponse();
  const newHistory = deferredResponse();
  const newReply = deferredResponse();
  const selection = (threadId: string) => ({
    ...v3Response('selection', { selectionType: 'todo', interruptId: `selection-${threadId}`,
      candidates: [{ choice: 1, title: `${threadId} 과제` }], allowRequery: true }),
    threadId,
  });
  queueResponses(['A', 'B'].map((threadId) => ({
    threadId, title: `${threadId} 방`, graphVersion: 'v3', messageCount: 2,
    createdAt: '2026-09-17', updatedAt: '2026-09-17',
  })), roomHistory('A', selection('A')));
  fetchMock.mockReturnValueOnce(oldReply.promise).mockReturnValueOnce(newHistory.promise).mockReturnValueOnce(newReply.promise);
  render(<LangGraphAgentChat />);
  fireEvent.click(await screen.findByRole('button', { name: '해당 없음/다시 검색' }));
  fireEvent.change(screen.getByRole('textbox', { name: '새 검색어' }), { target: { value: 'A 새 검색' } });
  const oldForm = screen.getByRole('form', { name: '후보 다시 검색' });
  fireEvent.click(screen.getByRole('button', { name: /A 과제/ }));
  fireEvent.click(screen.getByRole('button', { name: 'B 방' }));
  fireEvent.submit(oldForm);
  expect(fetchMock).toHaveBeenCalledTimes(4);
  expect(screen.getByRole('button', { name: /A 과제/ })).toBeDisabled();
  const oldResult = { ...v3Response('approval'), threadId: 'A', answer: 'A 뒤늦은 승인' };
  if (order === 'old-first') await oldReply.respond(oldResult);
  await newHistory.respond(roomHistory('B', selection('B')));
  const currentChoice = screen.getByRole('button', { name: /B 과제/ });
  expect(currentChoice).toBeEnabled();
  fireEvent.click(currentChoice);
  expect(fetchMock).toHaveBeenCalledTimes(5);
  expect(JSON.parse(fetchMock.mock.calls[4][1].body)).toEqual({
    question: '1번', threadId: 'B', resume: { interruptId: 'selection-B', selection: 1 },
  });
  if (order === 'history-first') await oldReply.respond(oldResult);
  expect(currentChoice).toBeDisabled();
  expect(screen.queryByText('A 뒤늦은 승인')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'B 방' }).closest('.agent-thread-item')).toHaveClass('is-active');
  await newReply.respond({ ...v3Response('approval'), threadId: 'B', answer: 'B 승인' });
  expect(screen.getByText('B 승인')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Serinder AI 질문'), { target: { value: '승인' } });
  expect(screen.getByRole('button', { name: '질문 보내기' })).toBeEnabled();
});

it('sends an arbitrary v3 period through the text interpreter with all form values', async () => {
  queueResponses(v3Response('fields', { inputSchema: { type: 'fields', fields: [
    { name: 'period', label: '조회 기간', type: 'text' },
    { name: 'duration', label: '소요 시간', type: 'number', defaultValue: 60 },
  ] } }), { intent: 'composite_read', answer: '기간 확인 완료', status: 'completed', metadata: { graphVersion: 'v3' } });
  render(<LangGraphAgentChat />);
  sendText('빈 시간 찾아줘');
  fireEvent.change(await screen.findByLabelText('조회 기간'), { target: { value: '다음 달 첫째 주 평일' } });
  fireEvent.click(screen.getByRole('button', { name: '입력 완료' }));
  expect(await screen.findByText('기간 확인 완료')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({
    interruptId: 'fields-id', text: '조회 기간: 다음 달 첫째 주 평일, 소요 시간: 60',
  });
});

it.each([
  ['이번 주', 0], ['다음 주', 1], ['지난 주', -1],
])('encodes the unambiguous period %s as DateSpec while preserving typed fields', async (period, offset) => {
  queueResponses(v3Response('fields', { inputSchema: { type: 'fields', fields: [
    { name: 'period', label: '조회 기간', type: 'text' },
    { name: 'duration', label: '소요 시간', type: 'number', defaultValue: 60 },
    { name: 'query', label: '검색어', type: 'text', defaultValue: '이번 주' },
  ] } }), { intent: 'composite_read', answer: '기간 확인 완료', status: 'completed', metadata: { graphVersion: 'v3' } });
  render(<LangGraphAgentChat />);
  sendText('빈 시간 찾아줘');
  fireEvent.change(await screen.findByLabelText('조회 기간'), { target: { value: period } });
  fireEvent.click(screen.getByRole('button', { name: '입력 완료' }));
  expect(await screen.findByText('기간 확인 완료')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({
    interruptId: 'fields-id', fields: { period: { kind: 'week', weekOffset: offset }, duration: 60, query: '이번 주' },
  });
});

it.each([
  ['start', '내일 오전10시'],
  ['start', '10:00'],
  ['start', '2026-09-18'],
  ['start', '2026-09-18T10:00:00'],
  ['start', '2026-02-30T10:00:00+09:00'],
  ['start', '2026-09-18T24:00:00+09:00'],
  ['date', '내일'],
  ['date', '2026-02-30'],
  ['due_date', '다음 주 금요일'],
  ['due_date', '2026-09-18T10:00:00'],
])('interprets the v3 temporal field %s=%s with every supplied form value', async (name, value) => {
  queueResponses(v3Response('fields', { inputSchema: { type: 'fields', fields: [
    { name, label: '요청 날짜', type: 'text' },
    { name: 'duration', label: '소요 시간(분)', type: 'number', defaultValue: 60 },
    { name: 'title', label: '제목', type: 'text', defaultValue: '복습' },
  ] } }), v3Response('approval'));
  render(<LangGraphAgentChat />);
  sendText('복습 일정 추가');
  fireEvent.change(await screen.findByLabelText('요청 날짜'), { target: { value } });
  fireEvent.click(screen.getByRole('button', { name: '입력 완료' }));
  expect(await screen.findByText('approval 요청')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({
    interruptId: 'fields-id', text: `요청 날짜: ${value}, 소요 시간(분): 60, 제목: 복습`,
  });
});

it.each([
  ['start', '2026-09-18T10:00:00+09:00'],
  ['start', '2026-09-18T01:00:00.123Z'],
  ['start', '2026-09-18T10:00-04:00'],
  ['date', '2028-02-29'],
  ['date', '2026-09-18T00:00:00+09:00'],
  ['due_date', '2026-09-30'],
  ['due_date', '2026-09-30T23:59:59+09:00'],
])('preserves the valid v3 temporal field %s=%s and numeric types', async (name, value) => {
  queueResponses(v3Response('fields', { inputSchema: { type: 'fields', fields: [
    { name, label: '요청 날짜', type: 'text', defaultValue: value },
    { name: 'duration', label: '소요 시간(분)', type: 'number', defaultValue: 30 },
  ] } }), v3Response('approval'));
  render(<LangGraphAgentChat />);
  sendText('복습 일정 추가');
  fireEvent.click(await screen.findByRole('button', { name: '입력 완료' }));
  expect(await screen.findByText('approval 요청')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({
    interruptId: 'fields-id', fields: { [name]: value, duration: 30 },
  });
});

it('interprets a natural-language start even alongside a structured week preset', async () => {
  queueResponses(v3Response('fields', { inputSchema: { type: 'fields', fields: [
    { name: 'period', label: '조회 기간', type: 'text', defaultValue: '이번 주' },
    { name: 'start', label: '시작', type: 'text', defaultValue: '내일 오전10시' },
    { name: 'duration', label: '소요 시간(분)', type: 'number', defaultValue: 60 },
  ] } }), v3Response('approval'));
  render(<LangGraphAgentChat />);
  sendText('복습 일정 추가');
  fireEvent.click(await screen.findByRole('button', { name: '입력 완료' }));
  expect(await screen.findByText('approval 요청')).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).resume).toEqual({
    interruptId: 'fields-id', text: '조회 기간: 이번 주, 시작: 내일 오전10시, 소요 시간(분): 60',
  });
});

// Wire shapes from v3 completion.result_response, executor.execute_read and
// mutations._readback. queueResponses serializes them through the real API client.
function v3Completion(results: unknown[], overrides: Record<string, unknown> = {}) {
  return {
    intent: 'composite_read', tool: null, answer: '조회 결과를 확인했어요.',
    data: { results }, status: 'completed', threadId: 'v3-room',
    metadata: { graphVersion: 'v3', executionStatus: 'satisfied', runId: 'run-1',
      goals: [], events: [], stepResults: {}, facts: {}, llmCalls: 1 },
    ...overrides,
  };
}

const resultNotice = {
  id: 'notice-1', courseId: 'course-1', courseName: '운영체제', title: '기말 과제 공지',
  body: '9월 30일까지 제출', author: '교수', publishedAt: '2026-09-17T09:00:00+09:00',
  sourceUrl: 'https://school.test/notice/1', raw: { token: 'SECRET_RAW' },
};
const resultTodo = {
  id: 'todo-1', type: 'PERSONAL_TODO', title: '과제 복습', courseName: '운영체제',
  startsAt: '2026-09-18T10:00:00+09:00', endsAt: '2026-09-18T11:00:00+09:00',
  scheduledDate: '2026-09-18', dueAt: '2026-09-30T23:59:59+09:00',
  duePrecision: 'datetime', deadlineKnown: true, allDay: false, completed: false,
  inLibrary: false, raw: { token: 'SECRET_RAW' },
};

it.each([
  ['academic_list', { candidates: [resultNotice] }],
  ['academic_search', { candidates: [resultNotice], selectedNotice: resultNotice }],
  ['academic_detail', { notice: resultNotice }],
  ['course_context', { course: { id: 'course-1', name: '운영체제' }, notices: [resultNotice] }],
])('renders the serialized v3 %s envelope as clickable notice cards', async (tool, output) => {
  queueResponses(v3Completion([{ goalId: 'read', tool, output, refs: ['notice-ref'] }]));
  render(<LangGraphAgentChat />);
  sendText('공지 확인');
  const notices = await screen.findByRole('region', { name: '공지 목록' });
  expect(within(notices).getByRole('link', { name: /기말 과제 공지/ })).toHaveAttribute('href', 'https://school.test/notice/1');
  expect(within(notices).getAllByText('기말 과제 공지')).toHaveLength(1);
  expect(screen.queryByText(/SECRET_RAW/)).not.toBeInTheDocument();
});

it('collapses a created Todo followed by its placement into the final schedule card', async () => {
  queueResponses(v3Completion([
    { goalId: 'create', tool: 'todo_mutation', output: {
      status: 'created', todo: { ...resultTodo, id: 'meeting-1', title: '미팅 회의' },
    } },
    { goalId: 'place', tool: 'schedule_mutation', output: {
      status: 'placed', todo: { ...resultTodo, id: 'meeting-1', title: '미팅 회의' },
    } },
  ], { answer: '미팅 회의 일정을 등록했습니다.' }));
  render(<LangGraphAgentChat />);
  sendText('내일 아침 10시에 미팅 회의 하나 잡아줘');

  const placed = await screen.findByRole('region', { name: '배치된 일정' });
  expect(within(placed).getByText('미팅 회의')).toBeInTheDocument();
  expect(screen.queryByRole('region', { name: '생성된 Todo' })).not.toBeInTheDocument();
});

it('shows a confirmed placement interval even when the Todo deadline is all-day', async () => {
  queueResponses(v3Completion([
    { goalId: 'place', tool: 'schedule_mutation', output: {
      status: 'placed', todo: {
        ...resultTodo,
        title: '삼성전자 미팅',
        startsAt: '2026-09-20T12:00:00+09:00',
        endsAt: '2026-09-20T13:00:00+09:00',
        scheduledDate: '2026-09-20',
        allDay: true,
      },
    } },
  ]));
  render(<LangGraphAgentChat />);
  sendText('삼성전자 미팅 배치');

  const placed = await screen.findByRole('region', { name: '배치된 일정' });
  expect(within(placed).getByText(/12:00–13:00/)).toBeInTheDocument();
});

it('keeps a true all-day imported event date-only even when transport timestamps exist', async () => {
  queueResponses(v3Completion([
    { goalId: 'planner', tool: 'planner_query', output: { plannerData: {
      scheduled: [{
        id: 'holiday-1', type: 'IMPORTED_EVENT', title: '회사 휴무일',
        startsAt: '2026-09-20T00:00:00+09:00', endsAt: '2026-09-21T00:00:00+09:00',
        scheduledDate: '2026-09-20', allDay: true,
      }],
      library: [], from: '2026-09-20', to: '2026-09-21',
    } } },
  ]));
  render(<LangGraphAgentChat />);
  sendText('시간표 보여줘');

  const planner = await screen.findByRole('region', { name: '시간표와 Todo' });
  expect(within(planner).getByText('9. 20.')).toBeInTheDocument();
  expect(within(planner).queryByText(/00:00/)).not.toBeInTheDocument();
});

it('includes the end date when a timed placement crosses midnight', async () => {
  queueResponses(v3Completion([
    { goalId: 'place', tool: 'schedule_mutation', output: {
      status: 'placed', todo: {
        ...resultTodo,
        title: '야간 점검',
        startsAt: '2026-09-20T23:30:00+09:00',
        endsAt: '2026-09-21T00:30:00+09:00',
        scheduledDate: '2026-09-20',
      },
    } },
  ]));
  render(<LangGraphAgentChat />);
  sendText('야간 점검 배치');

  const placed = await screen.findByRole('region', { name: '배치된 일정' });
  expect(within(placed).getByText(/23:30–9\. 21\. 00:30/)).toBeInTheDocument();
});

it('keeps the created Todo card when the dependent placement fails', async () => {
  queueResponses(v3Completion([
    { goalId: 'create', tool: 'todo_mutation', output: {
      status: 'created', todo: { ...resultTodo, id: 'meeting-1', title: '미팅 회의' },
    } },
    { goalId: 'place', tool: 'schedule_mutation', status: 'failed', error: '배치 실패', output: {
      status: 'failed', todo: { ...resultTodo, id: 'meeting-1', title: '미팅 회의' },
    } },
  ], { status: 'error', answer: '일정 배치에 실패했습니다.' }));
  render(<LangGraphAgentChat />);
  sendText('내일 아침 10시에 미팅 회의 하나 잡아줘');

  const created = await screen.findByRole('region', { name: '생성된 Todo' });
  expect(within(created).getByText('미팅 회의')).toBeInTheDocument();
  expect(screen.queryByRole('region', { name: '배치된 일정' })).not.toBeInTheDocument();
});

it('adapts serialized v3 planner, deadline and analysis envelopes without rendering duplicate raw data', async () => {
  const plannerData = { scheduled: [resultTodo], library: [], from: '2026-09-18', to: '2026-09-30' };
  queueResponses(v3Completion([
    { goalId: 'planner', tool: 'planner_query', refs: ['planner-ref'], output: {
      plannerData, scheduled: [resultTodo], unplaced_todos: [],
    } },
    { goalId: 'deadline', tool: 'deadline_summary', refs: ['deadline-ref'], output: {
      deadlines: [resultTodo], from: '2026-09-18', to: '2026-09-30',
    } },
    { goalId: 'analysis', tool: 'schedule_analysis', refs: ['analysis-ref'], output: {
      conflicts: [{ items: ['lecture-1', 'todo-1'] }],
      free_slots: [{ start: '2026-09-18T11:00:00+09:00', end: '2026-09-18T12:00:00+09:00' }],
      from: '2026-09-18', to: '2026-09-30',
    } },
  ]));
  render(<LangGraphAgentChat />);
  sendText('시간표와 마감, 빈 시간 확인');
  const planner = await screen.findByRole('region', { name: '시간표와 Todo' });
  expect(within(planner).getAllByText('과제 복습')).toHaveLength(1);
  expect(within(planner).getByText(/10:00–11:00/)).toBeInTheDocument();
  const deadlines = screen.getByRole('region', { name: '마감 일정' });
  expect(within(deadlines).getByText(/9월 30일/)).toBeInTheDocument();
  expect(within(deadlines).queryByText(/9월 18일/)).not.toBeInTheDocument();
  const analysis = screen.getByRole('region', { name: '일정 분석' });
  expect(within(analysis).getByText('lecture-1 · todo-1')).toBeInTheDocument();
  expect(within(analysis).getByText(/11:00–12:00/)).toBeInTheDocument();
  expect(screen.queryByText(/SECRET_RAW/)).not.toBeInTheDocument();
});

it('renders serialized v3 todo lookup and sync status using the existing result groups', async () => {
  queueResponses(v3Completion([
    { goalId: 'lookup', tool: 'todo_resolve', refs: ['todo-ref'], output: {
      candidates: [resultTodo], selectedTodo: resultTodo,
    } },
    { goalId: 'sync', tool: 'sync_status', refs: ['sync-ref'], output: {
      noticeCount: 3, lastSyncedAt: '2026-09-17T09:00:00+09:00',
    } },
  ]));
  render(<LangGraphAgentChat />);
  sendText('과제와 동기화 확인');
  const todos = await screen.findByRole('region', { name: 'Todo 조회' });
  expect(within(todos).getAllByText('과제 복습')).toHaveLength(1);
  expect(within(screen.getByRole('region', { name: '동기화 상태' })).getByText('공지 3개')).toBeInTheDocument();
  expect(screen.queryByText(/SECRET_RAW/)).not.toBeInTheDocument();
});

it.each([
  ['todo_mutation', 'created', '생성된 Todo'],
  ['todo_mutation', 'updated', '수정된 Todo'],
  ['todo_mutation', 'deleted', '삭제된 Todo'],
  ['schedule_mutation', 'placed', '배치된 일정'],
  ['schedule_mutation', 'moved', '이동된 일정'],
  ['schedule_mutation', 'resized', '시간 변경된 일정'],
  ['schedule_mutation', 'removed', '배치 해제된 일정'],
])('renders the verified serialized v3 %s/%s outcome', async (tool, status, label) => {
  queueResponses(v3Completion([{ goalId: 'write', tool, output: {
    status, todo: resultTodo, ...(status === 'deleted' ? { deletedTodoId: 'todo-1' } : {}),
  } }]));
  render(<LangGraphAgentChat />);
  sendText('과제 변경');
  const result = await screen.findByRole('region', { name: label });
  expect(within(result).getAllByText('과제 복습')).toHaveLength(1);
  expect(screen.queryByText(/SECRET_RAW/)).not.toBeInTheDocument();
});

it('keeps serialized v3 partial results visible beside the failure answer', async () => {
  queueResponses(v3Completion([
    { goalId: 'read', tool: 'academic_detail', output: { notice: resultNotice }, refs: ['notice-ref'] },
    { goalId: 'create', tool: 'todo_mutation', output: { status: 'created', todo: resultTodo } },
  ], {
    status: 'error', answer: '일부 작업만 완료했습니다.\n\n배치 실패: READBACK_MISMATCH',
    metadata: { graphVersion: 'v3', executionStatus: 'partial', runId: 'run-1' },
  }));
  render(<LangGraphAgentChat />);
  sendText('공지로 과제를 만들고 배치');
  expect(await screen.findByRole('alert')).toHaveTextContent('배치 실패: READBACK_MISMATCH');
  expect(screen.getByRole('link', { name: /기말 과제 공지/ })).toBeInTheDocument();
  expect(within(screen.getByRole('region', { name: '생성된 Todo' })).getByText('과제 복습')).toBeInTheDocument();
  expect(screen.queryByRole('region', { name: '배치된 일정' })).not.toBeInTheDocument();
});

it('does not turn failed, unknown or malformed v3 result envelopes into success cards', async () => {
  queueResponses(v3Completion([
    null,
    { tool: 'academic_detail', output: null },
    { tool: 'unrecognized', output: { raw: { token: 'SECRET_RAW' } } },
    { tool: 'todo_mutation', status: 'failed', error: '저장 실패', output: { status: 'created', todo: resultTodo } },
    { tool: 'schedule_mutation', output: { status: 'unknown', todo: resultTodo } },
  ], { status: 'error', answer: '저장 여부를 확인하지 못했습니다.' }));
  render(<LangGraphAgentChat />);
  sendText('과제 변경');
  expect(await screen.findByRole('alert')).toHaveTextContent('저장 여부를 확인하지 못했습니다.');
  expect(screen.queryByText('과제 복습')).not.toBeInTheDocument();
  expect(screen.queryByText(/SECRET_RAW/)).not.toBeInTheDocument();
});
