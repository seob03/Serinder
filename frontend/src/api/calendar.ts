import { apiRequest } from './client';

export interface SkippedEvent {
  sequence: number | null;
  summary: string | null;
  reason: string;
}

export interface ImportResult {
  created: number;
  updated: number;
  archived: number;
  restored: number;
  skipped: number;
  skippedEvents: SkippedEvent[];
}

export function uploadCalendar(file: File): Promise<ImportResult> {
  const body = new FormData();
  body.append('file', file);
  return apiRequest<ImportResult>('/api/calendar-imports', { method: 'POST', body });
}
