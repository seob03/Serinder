import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { LangGraphAgentChat } from './LangGraphAgentChat';


const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it('resumes an approval in the same thread when the user answers', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'todo_create',
      tool: 'todo_mutation',
      answer: '승인 또는 취소를 입력해 주세요.',
      data: null,
      metadata: {},
      status: 'awaiting_approval',
      threadId: 'thread-1',
      pendingQuestion: '승인 또는 취소를 입력해 주세요.',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'todo_create',
      tool: 'todo_mutation',
      answer: '변경사항을 적용했어요.',
      data: null,
      metadata: {},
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
    body: JSON.stringify({ question: '승인', threadId: 'thread-1', resume: { approved: true } }),
  });
});

it('renders Todo candidates and resumes with the selected choice', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'todo_delete',
      tool: null,
      answer: '수정하거나 삭제할 Todo를 선택해 주세요.',
      data: null,
      metadata: {
        selectionType: 'todo',
        candidateOptions: [
          { choice: 1, title: '운영체제 과제1', courseName: '운영체제', scheduledDate: '2026-09-10', location: '보관함' },
          { choice: 2, title: '운영체제 과제2', courseName: '운영체제', scheduledDate: '2026-09-11', location: '시간표' },
        ],
      },
      status: 'needs_input',
      threadId: 'thread-selection',
      pendingQuestion: '수정하거나 삭제할 Todo를 선택해 주세요.',
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'todo_delete',
      tool: null,
      answer: '다음 변경을 적용할까요?',
      data: null,
      metadata: {},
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
  expect(fetchMock.mock.calls[1][1]).toMatchObject({
    body: JSON.stringify({
      question: '1번',
      threadId: 'thread-selection',
      resume: { selection: '1번' },
    }),
  });
});

it('renders a guided form for missing fields and resumes with submitted values', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify({
      intent: 'todo_create',
      tool: null,
      answer: '날짜, 시작 시각, 소요 시간을 입력해 주세요.',
      data: null,
      metadata: {
        missingFields: ['date', 'start', 'duration'],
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
      intent: 'todo_create',
      tool: null,
      answer: '다음 변경을 적용할까요?',
      data: null,
      metadata: {},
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
  expect(fetchMock.mock.calls[1][1]).toMatchObject({
    body: JSON.stringify({
      question: '날짜: 2026-09-04, 시작 시각: 10:00, 소요 시간(분): 60',
      threadId: 'thread-fields',
      resume: { date: '2026-09-04', start: '10:00', duration: 60 },
    }),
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
          intent: 'notice_list',
          tool: 'academic_list',
          answer: '공지 1개를 찾았어요.',
          data: { notices: [], lastSyncedAt: null },
          metadata: {},
          status: 'completed',
        },
        createdAt: '2026-09-05T00:00:01Z',
      },
    ]), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  render(<LangGraphAgentChat />);

  expect(await screen.findByText('지난 공지 보여줘')).toBeInTheDocument();
  expect(screen.getByText('공지 1개를 찾았어요.')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '공지 기록' })).toBeInTheDocument();
  expect(fetchMock.mock.calls[1][0]).toContain('/v1/agent/threads/thread-history/messages');
});

it('renders deadline and schedule-analysis result lists returned by the Agent', async () => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({
    intent: 'deadline_summary',
    tool: 'deadline_summary',
    answer: '마감 일정 2개를 정리했어요.',
    data: {
      planner: { scheduled: [], library: [], from: '2026-09-01', to: '2026-09-07' },
      deadlineSummary: {
        deadlines: [
          { id: 'todo-1', title: '운영체제 과제', deadline: '2026-09-04T23:59:00+09:00' },
          { id: 'todo-2', title: '과제 복습', deadline: '2026-09-06T23:59:00+09:00' },
        ],
      },
    },
    metadata: {}, status: 'completed', threadId: 'thread-result',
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
  expect(fetchMock.mock.calls[2][0]).toContain('/v1/agent/threads/thread-room');
  expect(fetchMock.mock.calls[2][1]).toMatchObject({ method: 'PATCH' });
});
