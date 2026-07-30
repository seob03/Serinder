import { apiRequest } from './client';

export interface EcampusSyncResult {
  scheduleCount: number;
  documentCount: number;
  partial: boolean;
}

export function syncEcampus(
  studentId: string,
  password: string,
): Promise<EcampusSyncResult> {
  return apiRequest<EcampusSyncResult>('/api/ecampus/sync', {
    method: 'POST',
    body: JSON.stringify({ studentId, password }),
  });
}
