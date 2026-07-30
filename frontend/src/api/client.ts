export interface ApiErrorBody {
  code: string;
  message: string;
  fieldErrors: Record<string, string>;
  traceId: string;
}

export class ApiRequestError extends Error {
  constructor(public readonly error: ApiErrorBody, public readonly status: number) {
    super(error.message);
  }
}

const mutationMethods = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const url = new URL(path, window.location.origin).toString();
  const method = (init.method ?? 'GET').toUpperCase();
  const headers = new Headers(init.headers);
  if (mutationMethods.has(method)) {
    await fetch(new URL('/api/auth/csrf', window.location.origin).toString(), { credentials: 'include' });
    const token = readCookie('XSRF-TOKEN');
    if (token) headers.set('X-XSRF-TOKEN', token);
  }
  if (init.body && !headers.has('Content-Type') && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(url, { ...init, method, headers, credentials: 'include' });
  if (!response.ok) {
    const error = await parseError(response);
    if (response.status === 401 && error.code === 'UNAUTHORIZED') {
      window.dispatchEvent(new Event('auth-expired'));
    }
    throw new ApiRequestError(error, response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function readCookie(name: string): string | undefined {
  const prefix = `${encodeURIComponent(name)}=`;
  return document.cookie.split(';').map((value) => value.trim())
    .find((value) => value.startsWith(prefix))?.slice(prefix.length);
}

async function parseError(response: Response): Promise<ApiErrorBody> {
  try {
    const body = await response.json() as Partial<ApiErrorBody>;
    return {
      code: body.code ?? 'REQUEST_FAILED',
      message: body.message ?? '요청을 처리하지 못했습니다.',
      fieldErrors: body.fieldErrors ?? {},
      traceId: body.traceId ?? '',
    };
  } catch {
    return { code: 'REQUEST_FAILED', message: '요청을 처리하지 못했습니다.', fieldErrors: {}, traceId: '' };
  }
}
