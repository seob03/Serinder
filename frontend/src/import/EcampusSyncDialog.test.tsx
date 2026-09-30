import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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
    mode: 'schedules' as const,
    onClose: vi.fn(),
    onSynced: vi.fn(),
    ...overrides,
  };
  render(<EcampusSyncDialog {...props} />);
  return props;
}

it('shows schedule progress and clears credentials after completion', async () => {
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
    if (pathname === '/api/ecampus/schedules/connect-jobs') {
      return json(syncJob({
        type: 'SCHEDULES',
        step: 'FETCHING_CALENDAR',
        completedSteps: 1,
        totalSteps: 4,
      }), 202);
    }
    if (pathname === '/api/ecampus/sync-jobs/schedule-job') {
      return json(syncJob({
        type: 'SCHEDULES',
        status: 'COMPLETED',
        step: 'IMPORTING_SCHEDULES',
        completedSteps: 4,
        totalSteps: 4,
        scheduleCount: 24,
        autoRefreshEnabled: true,
      }));
    }
    throw new Error(`Unexpected ${pathname}`);
  });
  const props = renderDialog();
  const studentId = screen.getByLabelText('세종대학교 학번');
  const password = screen.getByLabelText('세종대학교 비밀번호');

  expect(password).toHaveAttribute('type', 'password');
  expect(studentId).toHaveAttribute('autocomplete', 'off');
  expect(password).toHaveAttribute('autocomplete', 'off');

  fireEvent.change(studentId, { target: { value: '22010000' } });
  fireEvent.change(password, { target: { value: 'secret-password' } });
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결' }));

  expect(await screen.findByRole('heading', { name: 'eCampus 일정 연결 중' }))
    .toBeInTheDocument();
  expect(screen.getByText('eCampus 일정을 가져오고 있어요')).toBeInTheDocument();
  expect(screen.getByText('2 / 4단계')).toBeInTheDocument();
  expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '1');
  expect(screen.getByText('포털 로그인')).toBeInTheDocument();
  expect(screen.getByText('Serinder에 일정 반영')).toBeInTheDocument();
  expect(fetchMock.mock.calls.filter(([input]) =>
    new URL(String(input)).pathname === '/api/ecampus/schedules/connect-jobs')).toHaveLength(1);

  const syncCall = fetchMock.mock.calls.find(([input]) =>
    new URL(String(input)).pathname === '/api/ecampus/schedules/connect-jobs');
  expect(syncCall).toBeDefined();
  const request = new Request(syncCall![0], syncCall![1]);
  await expect(request.clone().json()).resolves.toEqual({
    studentId: '22010000',
    password: 'secret-password',
  });

  const completedPanel = (await screen.findByRole('heading', {
    name: '일정 연결이 완료됐어요',
  })).closest('section');
  expect(completedPanel).toHaveClass(
    'ecampus-sync-progress',
    'ecampus-sync-progress--complete',
  );
  expect(within(completedPanel!).getByText('완료')).toBeInTheDocument();
  expect(within(completedPanel!).getByRole('progressbar'))
    .toHaveAttribute('aria-valuenow', '4');
  expect(completedPanel?.querySelectorAll('.sync-step--complete')).toHaveLength(4);
  expect(screen.getByText('일정 24개')).toBeInTheDocument();
  expect(screen.getByText('1시간마다 자동으로 갱신됩니다.')).toBeInTheDocument();
  expect(screen.queryByText(/검색 자료/)).not.toBeInTheDocument();
  expect(screen.queryByDisplayValue('22010000')).not.toBeInTheDocument();
  expect(screen.queryByDisplayValue('secret-password')).not.toBeInTheDocument();
  expect(props.onSynced).toHaveBeenCalledTimes(1);
});

it('imports documents without showing schedule results', async () => {
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    if (new URL(request.url).pathname === '/api/auth/csrf') {
      return json({ token: 'csrf-token' });
    }
    return json({ documentCount: 22, partial: false });
  });
  const props = renderDialog({ mode: 'documents' as const });

  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'secret-password' },
  });
  fireEvent.click(screen.getByRole('button', { name: '검색 자료 가져오기' }));

  expect(await screen.findByText('검색 자료를 가져왔어요')).toBeInTheDocument();
  expect(screen.getByText('검색 자료 22개')).toBeInTheDocument();
  expect(screen.queryByText(/일정 \d+개/)).not.toBeInTheDocument();
  expect(fetchMock.mock.calls.filter(([input]) =>
    new URL(String(input)).pathname === '/api/ecampus/documents/sync')).toHaveLength(1);
  expect(props.onSynced).toHaveBeenCalledTimes(1);
});

it('shows notice progress before completing the refresh', async () => {
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
    if (pathname === '/api/ecampus/notices/sync-jobs') {
      return json(syncJob({
        jobId: 'notice-job',
        type: 'NOTICES',
        step: 'COLLECTING_NOTICES',
        completedSteps: 1,
        totalSteps: 3,
      }), 202);
    }
    if (pathname === '/api/ecampus/sync-jobs/notice-job') {
      return json(syncJob({
        jobId: 'notice-job',
        type: 'NOTICES',
        status: 'COMPLETED',
        step: 'INDEXING_NOTICES',
        completedSteps: 3,
        totalSteps: 3,
        noticeCount: 3,
        partial: false,
      }));
    }
    throw new Error(`Unexpected ${pathname}`);
  });
  const props = renderDialog({ mode: 'notices' as const });

  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'secret-password' },
  });
  fireEvent.click(screen.getByRole('button', { name: '공지 새로고침' }));

  expect(await screen.findByRole('heading', { name: '공지 새로고침 중' }))
    .toBeInTheDocument();
  expect(screen.getByText('최신 공지를 모으고 있어요')).toBeInTheDocument();
  expect(screen.getByText('2 / 3단계')).toBeInTheDocument();
  const completedPanel = (await screen.findByRole('heading', {
    name: '공지를 새로 가져왔어요',
  })).closest('section');
  expect(completedPanel).toHaveClass(
    'ecampus-sync-progress',
    'ecampus-sync-progress--complete',
  );
  expect(within(completedPanel!).getByText('완료')).toBeInTheDocument();
  expect(within(completedPanel!).getByRole('progressbar'))
    .toHaveAttribute('aria-valuenow', '3');
  expect(completedPanel?.querySelectorAll('.sync-step--complete')).toHaveLength(3);
  expect(screen.getByText('공지 3개')).toBeInTheDocument();
  expect(screen.queryByText(/검색 자료 \d+개/)).not.toBeInTheDocument();
  expect(fetchMock.mock.calls.filter(([input]) =>
    new URL(String(input)).pathname === '/api/ecampus/notices/sync-jobs')).toHaveLength(1);
  expect(props.onSynced).toHaveBeenCalledWith('notices');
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
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결' }));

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
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결' }));

  expect(await screen.findByRole('alert')).toHaveTextContent(message);
});

it('clears credentials whenever the dialog closes', async () => {
  const { rerender } = render(<EcampusSyncDialog open mode="schedules" onClose={vi.fn()} onSynced={vi.fn()} />);
  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'secret-password' },
  });

  rerender(<EcampusSyncDialog open={false} mode="schedules" onClose={vi.fn()} onSynced={vi.fn()} />);
  rerender(<EcampusSyncDialog open mode="schedules" onClose={vi.fn()} onSynced={vi.fn()} />);

  expect(screen.getByLabelText('세종대학교 학번')).toHaveValue('');
  expect(screen.getByLabelText('세종대학교 비밀번호')).toHaveValue('');
});

it('shows the document-only partial warning without a schedule count', async () => {
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    if (new URL(request.url).pathname === '/api/auth/csrf') {
      return json({ token: 'csrf-token' });
    }
    return json({ documentCount: 2, partial: true });
  });
  renderDialog({ mode: 'documents' as const });

  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'secret-password' },
  });
  fireEvent.click(screen.getByRole('button', { name: '검색 자료 가져오기' }));

  expect(await screen.findByText('일부 자료를 가져오지 못했어요'))
    .toBeInTheDocument();
  expect(screen.getByText('검색 자료 2개')).toBeInTheDocument();
  expect(screen.queryByText(/일정 \d+개/)).not.toBeInTheDocument();
});

it('ignores a schedule completion after closing and reopening in documents mode', async () => {
  let resolveSchedule!: (response: Response) => void;
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
    if (pathname === '/api/ecampus/schedules/connect-jobs') {
      return new Promise<Response>((resolve) => { resolveSchedule = resolve; });
    }
    throw new Error(`Unexpected ${pathname}`);
  });
  const props = { onClose: vi.fn(), onSynced: vi.fn() };
  const { rerender } = render(
    <EcampusSyncDialog {...props} open mode="schedules" />,
  );

  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'schedule-password' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결' }));
  await screen.findByRole('heading', { name: 'eCampus 일정 연결 중' });

  rerender(<EcampusSyncDialog {...props} open={false} mode="schedules" />);
  rerender(<EcampusSyncDialog {...props} open mode="documents" />);
  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '33010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'document-password' },
  });

  await act(async () => {
    resolveSchedule(json({ scheduleCount: 24, autoRefreshEnabled: true }));
    await Promise.resolve();
  });

  expect(screen.getByRole('heading', { name: '검색 자료 가져오기' })).toBeInTheDocument();
  expect(screen.queryByText('일정 연결이 완료됐어요')).not.toBeInTheDocument();
  expect(screen.getByLabelText('세종대학교 학번')).toHaveValue('33010000');
  expect(screen.getByLabelText('세종대학교 비밀번호')).toHaveValue('document-password');
  expect(screen.getByRole('button', { name: '검색 자료 가져오기' })).toBeEnabled();
  expect(props.onSynced).not.toHaveBeenCalled();
});

it('invalidates an already-settled request before its close callback runs', async () => {
  let resolveSchedule!: (response: Response) => void;
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
    if (pathname === '/api/ecampus/schedules/connect-jobs') {
      return new Promise<Response>((resolve) => { resolveSchedule = resolve; });
    }
    throw new Error(`Unexpected ${pathname}`);
  });
  const props = renderDialog();
  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'schedule-password' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결' }));
  await screen.findByRole('heading', { name: 'eCampus 일정 연결 중' });

  resolveSchedule(json({ scheduleCount: 24, autoRefreshEnabled: true }));
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결 창 닫기' }));
  await act(async () => { await Promise.resolve(); });

  expect(props.onClose).toHaveBeenCalledTimes(1);
  expect(props.onSynced).not.toHaveBeenCalled();
  expect(screen.queryByText('일정 연결이 완료됐어요')).not.toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'eCampus 일정 연결 중' })).toBeInTheDocument();
});

it('invalidates an already-settled request during a direct mode rerender', async () => {
  let resolveSchedule!: (response: Response) => void;
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
    if (pathname === '/api/ecampus/schedules/connect-jobs') {
      return new Promise<Response>((resolve) => { resolveSchedule = resolve; });
    }
    throw new Error(`Unexpected ${pathname}`);
  });
  const props = { onClose: vi.fn(), onSynced: vi.fn() };
  const { rerender } = render(
    <EcampusSyncDialog {...props} open mode="schedules" />,
  );
  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'schedule-password' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결' }));
  await screen.findByRole('heading', { name: 'eCampus 일정 연결 중' });

  resolveSchedule(json({ scheduleCount: 24, autoRefreshEnabled: true }));
  rerender(<EcampusSyncDialog {...props} open mode="documents" />);
  await act(async () => { await Promise.resolve(); });

  expect(screen.getByRole('heading', { name: '검색 자료 가져오기' })).toBeInTheDocument();
  expect(screen.queryByText('일정 연결이 완료됐어요')).not.toBeInTheDocument();
  expect(props.onSynced).not.toHaveBeenCalled();
});

it('resets a completed schedule result when its mode changes while open', async () => {
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    if (new URL(request.url).pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
    return json(syncJob({
      type: 'SCHEDULES',
      status: 'COMPLETED',
      step: 'IMPORTING_SCHEDULES',
      completedSteps: 4,
      totalSteps: 4,
      scheduleCount: 24,
      autoRefreshEnabled: true,
    }), 202);
  });
  const props = { onClose: vi.fn(), onSynced: vi.fn() };
  const { rerender } = render(
    <EcampusSyncDialog {...props} open mode="schedules" />,
  );
  fireEvent.change(screen.getByLabelText('세종대학교 학번'), {
    target: { value: '22010000' },
  });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), {
    target: { value: 'schedule-password' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결' }));
  expect(await screen.findByText('일정 연결이 완료됐어요')).toBeInTheDocument();

  rerender(<EcampusSyncDialog {...props} open mode="documents" />);

  expect(screen.getByRole('heading', { name: '검색 자료 가져오기' })).toBeInTheDocument();
  expect(screen.queryByText('일정 연결이 완료됐어요')).not.toBeInTheDocument();
  expect(screen.getByLabelText('세종대학교 학번')).toHaveValue('');
  expect(screen.getByLabelText('세종대학교 비밀번호')).toHaveValue('');
  expect(screen.getByRole('button', { name: '검색 자료 가져오기' })).toBeDisabled();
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
  const { rerender } = render(<EcampusSyncDialog {...props} mode="schedules" open />);

  await waitFor(() => expect(screen.getByRole('button', {
    name: 'eCampus 일정 연결 창 닫기',
  })).toHaveFocus());
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  expect(props.onClose).toHaveBeenCalledTimes(1);

  rerender(<EcampusSyncDialog {...props} mode="schedules" open={false} />);
  expect(launcher).toHaveFocus();
});

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function syncJob(overrides: Record<string, unknown> = {}) {
  return {
    jobId: 'schedule-job',
    type: 'SCHEDULES',
    status: 'RUNNING',
    step: 'AUTHENTICATING',
    completedSteps: 0,
    totalSteps: 4,
    elapsedSeconds: 1,
    scheduleCount: null,
    autoRefreshEnabled: null,
    lastRefreshedAt: null,
    noticeCount: null,
    partial: null,
    errorCode: null,
    ...overrides,
  };
}
