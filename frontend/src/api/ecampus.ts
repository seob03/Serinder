import { apiRequest } from './client';

export interface EcampusScheduleConnectionResult {
  scheduleCount: number;
  autoRefreshEnabled: boolean;
  lastRefreshedAt?: string;
}

export type EcampusSyncJobType = 'SCHEDULES' | 'NOTICES';
export type EcampusSyncJobStatus = 'QUEUED' | 'RUNNING' | 'COMPLETED' | 'FAILED';
export type EcampusSyncStep =
  | 'AUTHENTICATING'
  | 'FETCHING_CALENDAR'
  | 'DISCOVERING_COURSES'
  | 'IMPORTING_SCHEDULES'
  | 'COLLECTING_NOTICES'
  | 'INDEXING_NOTICES';

export interface EcampusSyncJob {
  jobId: string;
  type: EcampusSyncJobType;
  status: EcampusSyncJobStatus;
  step: EcampusSyncStep;
  completedSteps: number;
  totalSteps: number;
  elapsedSeconds: number;
  scheduleCount: number | null;
  autoRefreshEnabled: boolean | null;
  lastRefreshedAt: string | null;
  noticeCount: number | null;
  partial: boolean | null;
  errorCode: string | null;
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

export function startEcampusScheduleJob(
  studentId: string,
  password: string,
): Promise<EcampusSyncJob> {
  return startEcampusSyncJob('/api/ecampus/schedules/connect-jobs', studentId, password);
}

export function startEcampusNoticeJob(
  studentId: string,
  password: string,
): Promise<EcampusSyncJob> {
  return startEcampusSyncJob('/api/ecampus/notices/sync-jobs', studentId, password);
}

export function getEcampusSyncJob(jobId: string): Promise<EcampusSyncJob> {
  return apiRequest<EcampusSyncJob>(`/api/ecampus/sync-jobs/${encodeURIComponent(jobId)}`);
}

function startEcampusSyncJob(
  path: string,
  studentId: string,
  password: string,
): Promise<EcampusSyncJob> {
  return apiRequest<EcampusSyncJob>(path, {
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
