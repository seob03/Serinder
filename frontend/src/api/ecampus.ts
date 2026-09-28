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

export interface EcampusNoticeSyncResult {
  noticeCount: number;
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

export interface EcampusNoticeListResult {
  notices: EcampusNotice[];
  lastSyncedAt: string | null;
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

export function syncEcampusNotices(
  studentId: string,
  password: string,
): Promise<EcampusNoticeSyncResult> {
  return apiRequest<EcampusNoticeSyncResult>('/api/ecampus/notices/sync', {
    method: 'POST',
    body: JSON.stringify({ studentId, password }),
  });
}

export function getEcampusNotices(): Promise<EcampusNoticeListResult> {
  return apiRequest<EcampusNoticeListResult>('/api/ecampus/notices');
}
