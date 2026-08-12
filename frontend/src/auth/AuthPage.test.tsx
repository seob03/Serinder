import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import App from '../App';

type FetchHandler = (request: Request) => Response | Promise<Response>;

let handler: FetchHandler;
const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
  const request = new Request(input, init);
  return Promise.resolve(handler(request));
});

beforeEach(() => {
  fetchMock.mockClear();
  vi.stubGlobal('fetch', fetchMock);
  document.cookie = 'XSRF-TOKEN=; Max-Age=0; Path=/';
  localStorage.removeItem('serinder.app-rail-pinned');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it('shows a loading state while restoring the session', () => {
  handler = () => new Promise<Response>(() => undefined);

  render(<App />);

  expect(screen.getByRole('status')).toHaveTextContent('로그인 상태 확인 중');
});

it('restores an authenticated session through /api/auth/me', async () => {
  handler = (request) => {
    const path = new URL(request.url).pathname;
    if (path === '/api/auth/me') {
      expect(request.credentials).toBe('include');
      return json({ id: 'user-1', email: 'student@example.com' });
    }
    return dashboardReadResponse(path);
  };

  render(<App />);

  expect(await screen.findByRole('region', { name: '월간 달력' })).toBeInTheDocument();
  fireEvent.pointerEnter(screen.getByLabelText('공통 메뉴바 열기'));
  fireEvent.click(screen.getByRole('button', { name: '내정보 열기' }));
  expect(screen.getByText('student@example.com')).toBeInTheDocument();
});

it('signs in with a CSRF token and opens the authenticated app', async () => {
  handler = async (request) => {
    const path = new URL(request.url).pathname;
    if (path === '/api/auth/me') return jsonError('UNAUTHORIZED', 401);
    if (path === '/api/auth/csrf') {
      document.cookie = 'XSRF-TOKEN=csrf-token; Path=/';
      return json({ token: 'csrf-token' });
    }
    if (path === '/api/auth/login') {
      expect(request.headers.get('X-XSRF-TOKEN')).toBe('csrf-token');
      expect(request.headers.get('Content-Type')).toBe('application/json');
      expect(await request.json()).toEqual({
        email: 'student@example.com',
        password: 'strong-pass-123',
      });
      return json({ id: 'user-1', email: 'student@example.com' });
    }
    return dashboardReadResponse(path);
  };

  render(<App />);
  await fillLogin();
  fireEvent.click(screen.getByRole('button', { name: '로그인' }));

  expect(await screen.findByRole('region', { name: '월간 달력' })).toBeInTheDocument();
});

it('shows the invalid login response inline', async () => {
  handler = (request) => {
    const path = new URL(request.url).pathname;
    if (path === '/api/auth/me') return jsonError('UNAUTHORIZED', 401);
    if (path === '/api/auth/csrf') {
      document.cookie = 'XSRF-TOKEN=csrf-token; Path=/';
      return json({ token: 'csrf-token' });
    }
    return jsonError('INVALID_CREDENTIALS', 401);
  };

  render(<App />);
  await fillLogin();
  fireEvent.click(screen.getByRole('button', { name: '로그인' }));

  expect(await screen.findByText('이메일 또는 비밀번호가 올바르지 않습니다.')).toBeInTheDocument();
});

it('validates signup password confirmation and focuses the first error', async () => {
  handler = () => jsonError('UNAUTHORIZED', 401);
  render(<App />);
  await screen.findByRole('button', { name: '로그인' });
  fireEvent.click(screen.getByRole('button', { name: '회원가입으로 전환' }));
  fireEvent.change(screen.getByLabelText('이메일'), { target: { value: 'student@example.com' } });
  fireEvent.change(screen.getByLabelText('비밀번호'), { target: { value: 'strong-pass-123' } });
  fireEvent.change(screen.getByLabelText('비밀번호 확인'), { target: { value: 'different-pass-123' } });

  fireEvent.click(screen.getByRole('button', { name: '회원가입' }));

  expect(await screen.findByText('비밀번호가 일치하지 않습니다.')).toBeInTheDocument();
  expect(screen.getByLabelText('비밀번호 확인')).toHaveFocus();
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

it('shows a Korean duplicate-email message during signup', async () => {
  handler = (request) => {
    const path = new URL(request.url).pathname;
    if (path === '/api/auth/me') return jsonError('UNAUTHORIZED', 401);
    if (path === '/api/auth/csrf') {
      document.cookie = 'XSRF-TOKEN=csrf-token; Path=/';
      return json({ token: 'csrf-token' });
    }
    return jsonError('EMAIL_ALREADY_EXISTS', 409);
  };

  render(<App />);
  await screen.findByRole('button', { name: '로그인' });
  fireEvent.click(screen.getByRole('button', { name: '회원가입으로 전환' }));
  fireEvent.change(screen.getByLabelText('이메일'), { target: { value: 'student@example.com' } });
  fireEvent.change(screen.getByLabelText('비밀번호'), { target: { value: 'strong-pass-123' } });
  fireEvent.change(screen.getByLabelText('비밀번호 확인'), { target: { value: 'strong-pass-123' } });
  fireEvent.click(screen.getByRole('button', { name: '회원가입' }));

  expect(await screen.findByText('이미 가입된 이메일입니다.')).toBeInTheDocument();
});

it('logs out with CSRF and returns to the login form', async () => {
  handler = (request) => {
    const path = new URL(request.url).pathname;
    if (path === '/api/auth/me') return json({ id: 'user-1', email: 'student@example.com' });
    if (path === '/api/auth/csrf') {
      document.cookie = 'XSRF-TOKEN=csrf-token; Path=/';
      return json({ token: 'csrf-token' });
    }
    if (path === '/api/auth/logout') {
      expect(request.headers.get('X-XSRF-TOKEN')).toBe('csrf-token');
      return new Response(null, { status: 204 });
    }
    return dashboardReadResponse(path);
  };

  render(<App />);
  await screen.findByRole('region', { name: '월간 달력' });
  fireEvent.pointerEnter(screen.getByLabelText('공통 메뉴바 열기'));
  fireEvent.click(await screen.findByRole('button', { name: '내정보 열기' }));
  fireEvent.click(screen.getByRole('menuitem', { name: '로그아웃' }));

  expect(await screen.findByRole('button', { name: '로그인' })).toBeInTheDocument();
  await waitFor(() => expect(fetchMock.mock.calls.some(([input, init]) =>
    new URL(new Request(input, init).url).pathname === '/api/auth/logout')).toBe(true));
});

async function fillLogin() {
  await screen.findByRole('button', { name: '로그인' });
  fireEvent.change(screen.getByLabelText('이메일'), { target: { value: 'student@example.com' } });
  fireEvent.change(screen.getByLabelText('비밀번호'), { target: { value: 'strong-pass-123' } });
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function jsonError(code: string, status: number) {
  return json({ code, message: code, fieldErrors: {}, traceId: 'trace-1' }, status);
}

function dashboardReadResponse(path: string) {
  if ([
    '/api/courses',
    '/api/todo-colors',
    '/api/todo-folders',
    '/api/recurring-schedules',
    '/api/calendar-items/library',
    '/api/calendar-items',
  ].includes(path)) return json([]);
  return jsonError('NOT_FOUND', 404);
}
