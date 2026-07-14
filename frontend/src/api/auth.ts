import { apiRequest } from './client';

export interface AuthUser {
  id: string;
  email: string;
}

export const authApi = {
  me: () => apiRequest<AuthUser>('/api/auth/me'),
  login: (email: string, password: string) => apiRequest<AuthUser>('/api/auth/login', {
    method: 'POST', body: JSON.stringify({ email, password }),
  }),
  signup: (email: string, password: string) => apiRequest<AuthUser>('/api/auth/signup', {
    method: 'POST', body: JSON.stringify({ email, password }),
  }),
  logout: () => apiRequest<void>('/api/auth/logout', { method: 'POST' }),
};
