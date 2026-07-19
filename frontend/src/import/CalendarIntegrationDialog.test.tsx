import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { CalendarIntegrationDialog } from './CalendarIntegrationDialog';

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
    subscription: { configured: false },
    onClose: vi.fn(),
    onImported: vi.fn(),
    onSaveSubscription: vi.fn().mockResolvedValue(undefined),
    onRefreshSubscription: vi.fn().mockResolvedValue(undefined),
    onDeleteSubscription: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
  render(<CalendarIntegrationDialog {...props} />);
  return props;
}

it('offers file import and URL subscription as two tabs', () => {
  renderDialog();

  expect(screen.getByRole('tab', { name: 'ICS 파일 가져오기' })).toHaveAttribute('aria-selected', 'true');
  fireEvent.click(screen.getByRole('tab', { name: 'URL 자동 구독' }));

  expect(screen.getByRole('tab', { name: 'URL 자동 구독' })).toHaveAttribute('aria-selected', 'true');
  expect(screen.getByLabelText('ICS 구독 URL')).toBeVisible();
});

it('uploads a selected ICS and keeps merge feedback in the dialog', async () => {
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    if (new URL(request.url).pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
    return json({ created: 2, updated: 1, archived: 0, restored: 0, skipped: 0, skippedEvents: [] });
  });
  const props = renderDialog();

  fireEvent.change(screen.getByLabelText('ICS 파일'), {
    target: { files: [new File(['BEGIN:VCALENDAR\nEND:VCALENDAR'], 'schedule.ics', { type: 'text/calendar' })] },
  });
  fireEvent.click(screen.getByRole('button', { name: '일정 가져오기' }));

  expect(await screen.findByText('새 일정 2개')).toBeInTheDocument();
  expect(screen.getByText('변경된 일정 1개')).toBeInTheDocument();
  expect(props.onImported).toHaveBeenCalledTimes(1);
});

it('rejects invalid or oversized files before upload', () => {
  renderDialog();
  fireEvent.change(screen.getByLabelText('ICS 파일'), {
    target: { files: [new File(['calendar'], 'calendar.txt', { type: 'text/plain' })] },
  });
  expect(screen.getByRole('alert')).toHaveTextContent('ICS 파일만 선택할 수 있습니다.');
  expect(fetchMock).not.toHaveBeenCalled();

  fireEvent.change(screen.getByLabelText('ICS 파일'), {
    target: { files: [new File([new Uint8Array(5 * 1024 * 1024 + 1)], 'large.ics', { type: 'text/calendar' })] },
  });
  expect(screen.getByRole('alert')).toHaveTextContent('5MB 이하');
  expect(fetchMock).not.toHaveBeenCalled();
});

it('retains the selected file and retries after a server parse error', async () => {
  let attempts = 0;
  fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    if (new URL(request.url).pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
    attempts += 1;
    return attempts === 1
      ? json({ code: 'INVALID_ICS', message: 'ICS 파일을 해석할 수 없습니다.', fieldErrors: {} }, 422)
      : json({ created: 1, updated: 0, archived: 0, restored: 0, skipped: 0, skippedEvents: [] });
  });
  renderDialog();
  fireEvent.change(screen.getByLabelText('ICS 파일'), {
    target: { files: [new File(['BEGIN:VCALENDAR'], 'retry.ics', { type: 'text/calendar' })] },
  });
  fireEvent.click(screen.getByRole('button', { name: '일정 가져오기' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('ICS 파일을 해석할 수 없습니다.');
  fireEvent.click(screen.getByRole('button', { name: '다시 시도' }));
  expect(await screen.findByText('새 일정 1개')).toBeInTheDocument();
  expect(attempts).toBe(2);
});

it('saves the URL and preserves the draft while switching tabs', async () => {
  const props = renderDialog();
  fireEvent.click(screen.getByRole('tab', { name: 'URL 자동 구독' }));
  const input = screen.getByLabelText('ICS 구독 URL');
  fireEvent.change(input, { target: { value: 'https://ecampus.example/calendar.ics?token=secret' } });
  fireEvent.click(screen.getByRole('tab', { name: 'ICS 파일 가져오기' }));
  fireEvent.click(screen.getByRole('tab', { name: 'URL 자동 구독' }));

  expect(input).toHaveValue('https://ecampus.example/calendar.ics?token=secret');
  fireEvent.click(screen.getByRole('button', { name: '자동 구독 시작' }));

  await waitFor(() => expect(props.onSaveSubscription).toHaveBeenCalledWith('https://ecampus.example/calendar.ics?token=secret'));
});

it('keeps subscription failures inside the URL panel and prevents duplicate actions', async () => {
  let rejectSave!: (reason?: unknown) => void;
  const save = vi.fn(() => new Promise<void>((_, reject) => { rejectSave = reject; }));
  renderDialog({ onSaveSubscription: save });
  fireEvent.click(screen.getByRole('tab', { name: 'URL 자동 구독' }));
  fireEvent.change(screen.getByLabelText('ICS 구독 URL'), { target: { value: 'https://example.com/calendar.ics' } });
  const submit = screen.getByRole('button', { name: '자동 구독 시작' });
  fireEvent.click(submit);

  expect(await screen.findByRole('button', { name: '연결 중…' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: '연결 중…' }));
  expect(save).toHaveBeenCalledTimes(1);
  rejectSave(new Error('failed'));
  expect(await screen.findByRole('alert')).toHaveTextContent('URL을 저장하지 못했습니다.');
});

it('shows a masked active subscription with refresh and delete controls', async () => {
  const props = renderDialog({
    subscription: {
      configured: true,
      active: true,
      maskedUrl: 'https://ecampus.sejong.ac.kr/••••••',
      lastRefreshedAt: '2026-07-19T08:00:00Z',
      created: 3,
      updated: 2,
    },
  });
  fireEvent.click(screen.getByRole('tab', { name: 'URL 자동 구독' }));

  expect(screen.getByText('자동 갱신 중')).toBeInTheDocument();
  expect(screen.getByText('https://ecampus.sejong.ac.kr/••••••')).toBeInTheDocument();
  expect(screen.queryByText(/secret/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '지금 새로고침' }));
  await waitFor(() => expect(props.onRefreshSubscription).toHaveBeenCalledTimes(1));
  fireEvent.click(screen.getByRole('button', { name: '구독 삭제' }));
  await waitFor(() => expect(props.onDeleteSubscription).toHaveBeenCalledTimes(1));
});

it('closes with Escape and traps focus within the active tab', async () => {
  const launcher = document.createElement('button');
  launcher.textContent = '연동 열기';
  document.body.append(launcher);
  launcher.focus();
  const props = renderDialog();
  const close = screen.getByRole('button', { name: 'ICS 연동 창 닫기' });
  await waitFor(() => expect(close).toHaveFocus());

  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  expect(props.onClose).toHaveBeenCalledTimes(1);
});

it('labels tab panels and supports arrow-key tab navigation', () => {
  renderDialog();
  const fileTab = screen.getByRole('tab', { name: 'ICS 파일 가져오기' });
  const filePanel = screen.getByRole('tabpanel');
  expect(filePanel).toHaveAttribute('aria-labelledby', fileTab.id);

  fireEvent.keyDown(fileTab, { key: 'ArrowRight' });
  expect(screen.getByRole('tab', { name: 'URL 자동 구독' })).toHaveAttribute('aria-selected', 'true');
  expect(screen.getByRole('tabpanel')).toHaveAccessibleName('URL 자동 구독');
});

it('restores focus to the launcher when the dialog closes', async () => {
  const launcher = document.createElement('button');
  launcher.textContent = '연동 열기';
  document.body.append(launcher);
  launcher.focus();
  const props = {
    subscription: { configured: false }, onClose: vi.fn(), onImported: vi.fn(),
    onSaveSubscription: vi.fn().mockResolvedValue(undefined),
    onRefreshSubscription: vi.fn().mockResolvedValue(undefined),
    onDeleteSubscription: vi.fn().mockResolvedValue(undefined),
  };
  const { rerender } = render(<CalendarIntegrationDialog {...props} open />);
  await waitFor(() => expect(screen.getByRole('button', { name: 'ICS 연동 창 닫기' })).toHaveFocus());

  rerender(<CalendarIntegrationDialog {...props} open={false} />);
  expect(launcher).toHaveFocus();
});

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}
