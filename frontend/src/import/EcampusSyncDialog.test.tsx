import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { EcampusSyncDialog } from './EcampusSyncDialog';

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  document.cookie = 'XSRF-TOKEN=csrf-token; Path=/';
});

afterEach(() => vi.unstubAllGlobals());

function renderDialog(overrides = {}) {
  const props = {
    open: true,
    onClose: vi.fn(),
    onSynced: vi.fn(),
    ...overrides,
  };
  render(<EcampusSyncDialog {...props} />);
  return props;
}

it('submits credentials once and clears them after a successful one-shot sync', async () => {
  let resolveSync!: (response: Response) => void;
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    if (new URL(request.url).pathname === '/api/auth/csrf') {
      return json({ token: 'csrf-token' });
    }
    return new Promise<Response>((resolve) => {
      resolveSync = resolve;
    });
  });
  const props = renderDialog();
  const studentId = screen.getByLabelText('세종대학교 학번');
  const password = screen.getByLabelText('세종대학교 비밀번호');

  expect(password).toHaveAttribute('type', 'password');
  expect(studentId).toHaveAttribute('autocomplete', 'off');
  expect(password).toHaveAttribute('autocomplete', 'off');

  fireEvent.change(studentId, { target: { value: '22010000' } });
  fireEvent.change(password, { target: { value: 'secret-password' } });
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 가져오기' }));

  const loading = await screen.findByRole('button', { name: '가져오는 중…' });
  expect(loading).toBeDisabled();
  fireEvent.click(loading);
  expect(fetchMock.mock.calls.filter(([input]) =>
    new URL(String(input)).pathname === '/api/ecampus/sync')).toHaveLength(1);

  const syncCall = fetchMock.mock.calls.find(([input]) =>
    new URL(String(input)).pathname === '/api/ecampus/sync');
  expect(syncCall).toBeDefined();
  const request = new Request(syncCall![0], syncCall![1]);
  await expect(request.clone().json()).resolves.toEqual({
    studentId: '22010000',
    password: 'secret-password',
  });

  resolveSync(json({ scheduleCount: 12, documentCount: 0, partial: false }));
  expect(await screen.findByText('동기화가 완료됐어요')).toBeInTheDocument();
  expect(screen.getByText('일정 12개')).toBeInTheDocument();
  expect(screen.getByText('검색 자료 0개')).toBeInTheDocument();
  expect(screen.queryByDisplayValue('22010000')).not.toBeInTheDocument();
  expect(screen.queryByDisplayValue('secret-password')).not.toBeInTheDocument();
  expect(props.onSynced).toHaveBeenCalledTimes(1);
});

it('shows a local credential error without expiring the Serinder session', async () => {
  const expired = vi.fn();
  window.addEventListener('auth-expired', expired);
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    if (new URL(request.url).pathname === '/api/auth/csrf') {
      return json({ token: 'csrf-token' });
    }
    return json({
      code: 'ECAMPUS_INVALID_CREDENTIALS',
      message: 'eCampus authentication failed',
      fieldErrors: {},
      traceId: 'trace-id',
    }, 401);
  });
  renderDialog();

  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'wrong-secret' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 가져오기' }));

  expect(await screen.findByRole('alert')).toHaveTextContent(
    '학번과 비밀번호를 확인해 주세요.',
  );
  expect(expired).not.toHaveBeenCalled();
  window.removeEventListener('auth-expired', expired);
});

it.each([
  [
    'ECAMPUS_PORTAL_LOGIN_FAILED',
    '세종 포털 로그인에 실패했습니다. 잠시 후 다시 시도해 주세요.',
  ],
  [
    'ECAMPUS_SSO_FAILED',
    '집현캠퍼스 연결에 실패했습니다. 잠시 후 다시 시도해 주세요.',
  ],
])('shows the failing eCampus authentication stage for %s', async (code, message) => {
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    if (new URL(request.url).pathname === '/api/auth/csrf') {
      return json({ token: 'csrf-token' });
    }
    return json({
      code,
      message: 'eCampus authentication failed',
      fieldErrors: {},
      traceId: 'trace-id',
    }, 502);
  });
  renderDialog();

  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'secret-password' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 가져오기' }));

  expect(await screen.findByRole('alert')).toHaveTextContent(message);
});

it('clears credentials whenever the dialog closes', async () => {
  const { rerender } = render(<EcampusSyncDialog open onClose={vi.fn()} onSynced={vi.fn()} />);
  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'secret-password' },
  });

  rerender(<EcampusSyncDialog open={false} onClose={vi.fn()} onSynced={vi.fn()} />);
  rerender(<EcampusSyncDialog open onClose={vi.fn()} onSynced={vi.fn()} />);

  expect(screen.getByLabelText('세종대학교 학번')).toHaveValue('');
  expect(screen.getByLabelText('세종대학교 비밀번호')).toHaveValue('');
});

it('distinguishes a partial sync result from complete success', async () => {
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    if (new URL(request.url).pathname === '/api/auth/csrf') {
      return json({ token: 'csrf-token' });
    }
    return json({ scheduleCount: 8, documentCount: 2, partial: true });
  });
  renderDialog();

  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'secret-password' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 가져오기' }));

  expect(await screen.findByText('일부 자료를 가져오지 못했어요'))
    .toBeInTheDocument();
  expect(screen.getByText('일정 8개')).toBeInTheDocument();
  expect(screen.getByText('검색 자료 2개')).toBeInTheDocument();
});

it('closes with Escape and restores focus to its launcher', async () => {
  const launcher = document.createElement('button');
  launcher.textContent = 'eCampus 열기';
  document.body.append(launcher);
  launcher.focus();
  const props = {
    onClose: vi.fn(),
    onSynced: vi.fn(),
  };
  const { rerender } = render(<EcampusSyncDialog {...props} open />);

  await waitFor(() => expect(screen.getByRole('button', {
    name: 'eCampus 동기화 창 닫기',
  })).toHaveFocus());
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  expect(props.onClose).toHaveBeenCalledTimes(1);

  rerender(<EcampusSyncDialog {...props} open={false} />);
  expect(launcher).toHaveFocus();
});

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}
