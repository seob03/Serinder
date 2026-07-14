import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ImportDialog } from './ImportDialog';

type FetchHandler = (request: Request) => Response | Promise<Response>;

let handler: FetchHandler;
const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
  Promise.resolve(handler(new Request(input, init))),
);

beforeEach(() => {
  fetchMock.mockClear();
  vi.stubGlobal('fetch', fetchMock);
  document.cookie = 'XSRF-TOKEN=csrf-token; Path=/';
});

afterEach(() => vi.unstubAllGlobals());

it('uploads an ICS and presents the merge counts', async () => {
  handler = importHandler({ created: 7, updated: 2, archived: 0, restored: 1, skipped: 0, skippedEvents: [] });
  const onImported = vi.fn();
  render(<ImportDialog open onClose={vi.fn()} onImported={onImported} />);

  fireEvent.change(screen.getByLabelText('ICS 파일'), {
    target: { files: [icsFile()] },
  });
  fireEvent.click(screen.getByRole('button', { name: '일정 가져오기' }));

  expect(await screen.findByText('새 일정 7개')).toBeInTheDocument();
  expect(screen.getByText('변경된 일정 2개')).toBeInTheDocument();
  expect(screen.getByText('복원된 일정 1개')).toBeInTheDocument();
  expect(onImported).toHaveBeenCalledTimes(1);
});

it('accepts an ICS dropped onto the drop zone', () => {
  handler = importHandler(emptyResult());
  render(<ImportDialog open onClose={vi.fn()} onImported={vi.fn()} />);

  fireEvent.drop(screen.getByTestId('ics-drop-zone'), {
    dataTransfer: { files: [icsFile('dropped.ics')] },
  });

  expect(screen.getByText('dropped.ics')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '일정 가져오기' })).toBeEnabled();
});

it('rejects a file with the wrong extension before upload', () => {
  handler = importHandler(emptyResult());
  render(<ImportDialog open onClose={vi.fn()} onImported={vi.fn()} />);

  fireEvent.change(screen.getByLabelText('ICS 파일'), {
    target: { files: [new File(['calendar'], 'calendar.txt', { type: 'text/plain' })] },
  });

  expect(screen.getByRole('alert')).toHaveTextContent('ICS 파일만 선택할 수 있습니다.');
  expect(fetchMock).not.toHaveBeenCalled();
});

it('rejects a file larger than 5MB before upload', () => {
  handler = importHandler(emptyResult());
  render(<ImportDialog open onClose={vi.fn()} onImported={vi.fn()} />);
  const tooLarge = new File([new Uint8Array(5 * 1024 * 1024 + 1)], 'large.ics', { type: 'text/calendar' });

  fireEvent.change(screen.getByLabelText('ICS 파일'), { target: { files: [tooLarge] } });

  expect(screen.getByRole('alert')).toHaveTextContent('5MB 이하');
  expect(fetchMock).not.toHaveBeenCalled();
});

it('shows a server parse error and retries the retained file', async () => {
  let attempts = 0;
  handler = (request) => {
    if (new URL(request.url).pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
    attempts += 1;
    if (attempts === 1) return jsonError('INVALID_ICS', 'ICS 파일을 해석할 수 없습니다.', 422);
    return json({ ...emptyResult(), created: 1 });
  };
  render(<ImportDialog open onClose={vi.fn()} onImported={vi.fn()} />);
  fireEvent.change(screen.getByLabelText('ICS 파일'), { target: { files: [icsFile()] } });
  fireEvent.click(screen.getByRole('button', { name: '일정 가져오기' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('ICS 파일을 해석할 수 없습니다.');
  fireEvent.click(screen.getByRole('button', { name: '다시 시도' }));

  expect(await screen.findByText('새 일정 1개')).toBeInTheDocument();
  expect(attempts).toBe(2);
});

it('discloses skipped event reasons and emphasizes archived counts', async () => {
  handler = importHandler({
    created: 0,
    updated: 0,
    archived: 3,
    restored: 0,
    skipped: 1,
    skippedEvents: [{ sequence: 4, summary: '시간 미정 수업', reason: '시작 시간이 없습니다.' }],
  });
  render(<ImportDialog open onClose={vi.fn()} onImported={vi.fn()} />);
  fireEvent.change(screen.getByLabelText('ICS 파일'), { target: { files: [icsFile()] } });
  fireEvent.click(screen.getByRole('button', { name: '일정 가져오기' }));

  expect(await screen.findByText('보관된 일정 3개')).toHaveClass('import-warning');
  fireEvent.click(screen.getByText('건너뛴 일정 1개'));
  expect(screen.getByText(/시간 미정 수업/)).toBeInTheDocument();
  expect(screen.getByText(/시작 시간이 없습니다/)).toBeInTheDocument();
});

it('disables actions while uploading', async () => {
  let resolveImport!: (response: Response) => void;
  handler = (request) => {
    if (new URL(request.url).pathname === '/api/auth/csrf') return json({ token: 'csrf-token' });
    return new Promise<Response>((resolve) => { resolveImport = resolve; });
  };
  render(<ImportDialog open onClose={vi.fn()} onImported={vi.fn()} />);
  fireEvent.change(screen.getByLabelText('ICS 파일'), { target: { files: [icsFile()] } });
  fireEvent.click(screen.getByRole('button', { name: '일정 가져오기' }));

  expect(await screen.findByRole('button', { name: '가져오는 중…' })).toBeDisabled();
  resolveImport(json(emptyResult()));
  await screen.findByText('가져오기가 완료되었습니다.');
});

it('traps focus inside the dialog and restores it on close', async () => {
  handler = importHandler(emptyResult());
  const onClose = vi.fn();
  render(<><button type="button">바깥 버튼</button><ImportDialog open onClose={onClose} onImported={vi.fn()} /></>);

  const close = screen.getByRole('button', { name: '가져오기 창 닫기' });
  await waitFor(() => expect(close).toHaveFocus());
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Tab', shiftKey: true });
  expect(screen.getByRole('button', { name: '파일 선택' })).toHaveFocus();
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Tab' });
  expect(close).toHaveFocus();
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  expect(onClose).toHaveBeenCalledTimes(1);
});

function importHandler(result: object): FetchHandler {
  return (request) => {
    const path = new URL(request.url).pathname;
    if (path === '/api/auth/csrf') return json({ token: 'csrf-token' });
    expect(path).toBe('/api/calendar-imports');
    expect(request.method).toBe('POST');
    expect(request.headers.get('X-XSRF-TOKEN')).toBe('csrf-token');
    return json(result);
  };
}

function icsFile(name = 'icalexport.ics') {
  return new File(['BEGIN:VCALENDAR\nEND:VCALENDAR'], name, { type: 'text/calendar' });
}

function emptyResult() {
  return { created: 0, updated: 0, archived: 0, restored: 0, skipped: 0, skippedEvents: [] };
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function jsonError(code: string, message: string, status: number) {
  return json({ code, message, fieldErrors: {}, traceId: 'trace-import' }, status);
}
