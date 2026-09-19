import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  createAgentThread,
  deleteAgentThread,
  getAgentThreadMessages,
  listAgentThreads,
  renameAgentThread,
} from './agent';

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it('loads chat rooms with the same cookie credentials as Agent queries', async () => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify([
    {
      threadId: 'thread-1',
      title: '이번 주 계획',
      createdAt: '2026-09-05T00:00:00Z',
      updatedAt: '2026-09-05T00:01:00Z',
      messageCount: 2,
    },
  ]), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  const rooms = await listAgentThreads();

  expect(rooms[0].threadId).toBe('thread-1');
  expect(fetchMock.mock.calls[0][0]).toBe('http://localhost:8200/v1/agent/threads');
  expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: 'GET', credentials: 'include' });
});

it('creates a room and fetches typed messages', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify({
      threadId: 'thread-2',
      title: '새 채팅',
      createdAt: '2026-09-05T00:00:00Z',
      updatedAt: '2026-09-05T00:00:00Z',
      messageCount: 0,
    }), { status: 201, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(JSON.stringify([
      {
        id: 'human-1',
        threadId: 'thread-2',
        role: 'human',
        content: '공지 보여줘',
        createdAt: '2026-09-05T00:00:00Z',
      },
    ]), { status: 200, headers: { 'Content-Type': 'application/json' } }));

  const room = await createAgentThread();
  const messages = await getAgentThreadMessages(room.threadId);

  expect(room.threadId).toBe('thread-2');
  expect(messages[0].role).toBe('human');
  expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: 'POST', credentials: 'include' });
  expect(fetchMock.mock.calls[1][0]).toBe('http://localhost:8200/v1/agent/threads/thread-2/messages');
});

it('renames a room and accepts an empty 204 delete response', async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(JSON.stringify({
      threadId: 'thread-1',
      title: '새 이름',
      createdAt: '2026-09-05T00:00:00Z',
      updatedAt: '2026-09-05T00:02:00Z',
      messageCount: 2,
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));

  const room = await renameAgentThread('thread-1', '새 이름');
  await deleteAgentThread('thread-1');

  expect(room.title).toBe('새 이름');
  expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: 'PATCH', credentials: 'include' });
  expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: 'DELETE', credentials: 'include' });
});

it('creates a v3 room with an optional graph version while preserving the default request', async () => {
  const room = { threadId: 'v3-room', title: 'v3', createdAt: '2026-09-17T00:00:00Z',
    updatedAt: '2026-09-17T00:00:00Z', messageCount: 0, graphVersion: 'v3' };
  fetchMock.mockImplementation(() => Promise.resolve(new Response(JSON.stringify(room), { status: 201 })));
  expect((await createAgentThread(' v3 ', 'v3')).graphVersion).toBe('v3');
  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ title: 'v3', graphVersion: 'v3' });
  await createAgentThread();
  expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({});
});
