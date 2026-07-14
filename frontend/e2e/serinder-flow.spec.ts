import { expect, test } from '@playwright/test';
import path from 'node:path';

const fixture = (name: string) => path.resolve(import.meta.dirname, '../../backend/src/test/resources', name);

test('signup, import, complete, add todo, and re-import without losing state', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: '회원가입으로 전환' }).click();
  await page.getByLabel('이메일').fill(`student-${Date.now()}@example.com`);
  await page.getByLabel('비밀번호', { exact: true }).fill('strong-pass-123');
  await page.getByLabel('비밀번호 확인').fill('strong-pass-123');
  await page.getByRole('button', { name: '회원가입', exact: true }).click();
  await expect(page.getByRole('heading', { name: '내 일정' })).toBeVisible();

  await page.getByRole('button', { name: 'ICS 가져오기' }).click();
  await page.getByLabel('ICS 파일').setInputFiles(fixture('e2e-initial.ics'));
  await page.getByRole('button', { name: '일정 가져오기' }).click();
  await expect(page.getByText('새 일정 2개')).toBeVisible();
  await page.getByRole('button', { name: '가져오기 창 닫기' }).click();

  await page.getByText('3주차 퀴즈 제출', { exact: true }).click();
  await page.getByLabel('메모').fill('시험 전에 복습');
  await page.getByRole('button', { name: '메모 저장' }).click();
  await page.getByRole('button', { name: '닫기' }).click();
  await page.getByLabel('3주차 퀴즈 제출 완료').check();
  await expect(page.getByLabel('3주차 퀴즈 제출 완료')).toBeChecked();

  await page.getByRole('button', { name: '새 할 일' }).click();
  await page.getByLabel('할 일 제목').fill('발표 자료 정리');
  await page.getByLabel('메모').fill('슬라이드 최종 확인');
  await page.getByRole('button', { name: '할 일 저장' }).click();
  await expect(page.getByText('발표 자료 정리', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'ICS 가져오기' }).click();
  await page.getByLabel('ICS 파일').setInputFiles(fixture('e2e-updated.ics'));
  await page.getByRole('button', { name: '일정 가져오기' }).click();
  await expect(page.getByText('변경된 일정 1개')).toBeVisible();
  await page.getByRole('button', { name: '가져오기 창 닫기' }).click();

  await page.getByText('3주차 퀴즈 제출', { exact: true }).click();
  await expect(page.getByLabel('메모')).toHaveValue('시험 전에 복습');
  await page.getByRole('button', { name: '닫기' }).click();
  await expect(page.getByLabel('3주차 퀴즈 제출 완료')).toBeChecked();
});
