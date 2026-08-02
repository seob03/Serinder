import { apiRequest } from './client';

export interface EcampusScheduleConnectionResult {
  scheduleCount: number;
  autoRefreshEnabled: boolean;
  lastRefreshedAt?: string;
}

export interface EcampusDocumentSyncResult {
  documentCount: number;
  partial: boolean;
}

export function connectEcampusSchedules(
  studentId: string,
  password: string,
): Promise<EcampusScheduleConnectionResult> {
  return apiRequest<EcampusScheduleConnectionResult>('/api/ecampus/schedules/connect', {
    method: 'POST',
    body: JSON.stringify({ studentId, password }),
  });
}

export function syncEcampusDocuments(
  studentId: string,
  password: string,
): Promise<EcampusDocumentSyncResult> {
  return apiRequest<EcampusDocumentSyncResult>('/api/ecampus/documents/sync', {
    method: 'POST',
    body: JSON.stringify({ studentId, password }),
  });
}
