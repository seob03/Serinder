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
