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

export interface EcampusNotice {
  id: string;
  courseId: string;
  courseName: string;
  title: string;
  body: string;
  bodyHtml?: string | null;
  author: string;
  publishedAt: string;
  sourceUrl: string;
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

export function getEcampusNotices(): Promise<EcampusNotice[]> {
  return apiRequest<EcampusNotice[]>('/api/ecampus/notices');
}
