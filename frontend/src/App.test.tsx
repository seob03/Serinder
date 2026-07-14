import { render, screen } from '@testing-library/react';
import App from './App';

it('renders the product name', () => {
  render(<App />);
  expect(screen.getByRole('heading', { name: '세린더' })).toBeInTheDocument();
});
