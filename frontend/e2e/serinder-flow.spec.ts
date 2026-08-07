import { expect, test } from '@playwright/test';

test('creates a Todo with a named color and exposes only eCampus integrations', async ({ page }) => {
  await page.goto(process.env.E2E_BASE_URL ?? '/');
  await page.getByRole('button', { name: '회원가입으로 전환' }).click();
  await page.getByLabel('이메일').fill(`student-${Date.now()}@example.com`);
  await page.getByLabel('비밀번호', { exact: true }).fill('strong-pass-123');
  await page.getByLabel('비밀번호 확인').fill('strong-pass-123');
  await page.getByRole('button', { name: '회원가입', exact: true }).click();
  await expect(page.getByRole('heading', { name: '내 캘린더' })).toBeVisible();

  await page.getByRole('button', { name: '새 할 일' }).click();
  await page.getByLabel('할 일 제목').fill('발표 자료 정리');
  await page.getByLabel('부가 설명 또는 과목명').fill('운영체제');
  await page.getByRole('button', { name: '기본 색상 1 색상 선택 열기' }).click();
  await page.getByRole('button', { name: '색상 추가' }).click();
  await page.getByLabel('색상 이름').fill('운영체제');
  await page.getByLabel('HEX 색상').fill('#7C3AED');
  await page.getByRole('button', { name: '추가 완료' }).click();
  await page.getByRole('option', { name: '운영체제 색상 선택' }).click();
  await page.getByRole('button', { name: '할 일 저장' }).click();
  await expect(page.getByRole('listitem', { name: '발표 자료 정리 일정', exact: true })).toBeVisible();

  await page.getByRole('button', { name: '연동 관리' }).click();
  await expect(page.getByRole('heading', { name: 'eCampus 일정 연결' })).toBeVisible();
  await expect(page.getByRole('heading', { name: '검색 자료 가져오기' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'ICS 일정 연동 열기' })).toHaveCount(0);
});
