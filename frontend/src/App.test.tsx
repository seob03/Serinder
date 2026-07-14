import { render, screen } from '@testing-library/react';
import { afterEach, vi } from 'vitest';
import App from './App';

afterEach(() => {
  vi.unstubAllGlobals();
});

it('renders the product name after checking the session', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve(
        new Response(
          JSON.stringify({
            code: 'UNAUTHORIZED',
            message: '로그인이 필요합니다.',
          }),
          {
            status: 401,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
      ),
    ),
  );

  render(<App />);
  expect(
    await screen.findByRole('heading', { name: '세린더' }),
  ).toBeInTheDocument();
});
