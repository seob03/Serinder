import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { getCalendarSubscription } from '../api/calendar';
import { startEcampusScheduleJob } from '../api/ecampus';
import { IntegrationsPage } from './IntegrationsPage';

vi.mock('../api/calendar', () => ({
  getCalendarSubscription: vi.fn(),
}));

vi.mock('../api/ecampus', () => ({
  startEcampusScheduleJob: vi.fn(),
  startEcampusNoticeJob: vi.fn(),
  getEcampusSyncJob: vi.fn(),
  syncEcampusDocuments: vi.fn(),
}));

const getSubscription = vi.mocked(getCalendarSubscription);

beforeEach(() => {
  getSubscription.mockReset();
  getSubscription.mockResolvedValue({
    configured: true,
    active: true,
    maskedUrl: 'https://ecampus.sejong.ac.kr/calendar/export_execute.php?authtoken=****',
    lastRefreshedAt: '2026-08-02T10:00:00+09:00',
  });
  vi.mocked(startEcampusScheduleJob).mockReset();
  vi.mocked(startEcampusScheduleJob).mockResolvedValue({
    jobId: 'schedule-job',
    type: 'SCHEDULES',
    status: 'COMPLETED',
    step: 'IMPORTING_SCHEDULES',
    completedSteps: 4,
    totalSteps: 4,
    elapsedSeconds: 2,
    scheduleCount: 9,
    autoRefreshEnabled: true,
    lastRefreshedAt: null,
    noticeCount: null,
    partial: null,
    errorCode: null,
  });
});

it('refreshes the connection summary after eCampus schedule setup', async () => {
  getSubscription.mockReset();
  getSubscription
    .mockResolvedValueOnce({ configured: false })
    .mockResolvedValueOnce({ configured: true, active: true, maskedUrl: 'https://••••••' });
  render(<IntegrationsPage />);

  await waitFor(() => expect(getSubscription).toHaveBeenCalledTimes(1));
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결 열기' }));
  fireEvent.change(screen.getByLabelText('세종대학교 학번'), { target: { value: '22010000' } });
  fireEvent.change(screen.getByLabelText('세종대학교 비밀번호'), { target: { value: 'secret-password' } });
  fireEvent.click(screen.getByRole('button', { name: /^eCampus 일정 연결$/ }));

  expect(await screen.findByText('일정 연결이 완료됐어요')).toBeInTheDocument();
  await waitFor(() => expect(getSubscription).toHaveBeenCalledTimes(2));
  expect(screen.getByRole('region', { name: '현재 eCampus 일정 연결' })).toHaveTextContent('자동 갱신 중');
});

it('shows the current subscription and only the eCampus integration dialogs', async () => {
  render(<IntegrationsPage />);

  expect(screen.getByRole('heading', { name: '연동 관리', level: 1 })).toBeInTheDocument();
  expect(await screen.findByText('자동 갱신 중')).toBeInTheDocument();
  expect(screen.getByText(/authtoken=\*\*\*\*/)).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결 열기' }));
  expect(screen.getByRole('dialog', { name: 'eCampus 일정 연결' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'eCampus 일정 연결 창 닫기' }));

  fireEvent.click(screen.getByRole('button', { name: '검색 자료 가져오기 열기' }));
  expect(screen.getByRole('dialog', { name: '검색 자료 가져오기' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '검색 자료 가져오기 창 닫기' }));

  expect(screen.queryByRole('button', { name: 'ICS 일정 연동 열기' })).not.toBeInTheDocument();
  expect(screen.getByText(/eCampus 자동 갱신/)).toBeInTheDocument();

  await waitFor(() => expect(getSubscription).toHaveBeenCalledTimes(1));
});
