import { expect, test } from '@playwright/test';

async function signUp(page: import('@playwright/test').Page) {
  await page.goto(process.env.E2E_BASE_URL ?? '/');
  await page.getByRole('button', { name: '회원가입으로 전환' }).click();
  await page.getByLabel('이메일').fill(`drag-color-${Date.now()}@example.com`);
  await page.getByLabel('비밀번호', { exact: true }).fill('strong-pass-123');
  await page.getByLabel('비밀번호 확인').fill('strong-pass-123');
  await page.getByRole('button', { name: '회원가입', exact: true }).click();
  await expect(page.getByRole('button', { name: '새 할 일' })).toBeVisible();
}

async function createTodo(page: import('@playwright/test').Page, title: string) {
  await page.getByRole('button', { name: '새 할 일' }).click();
  await page.getByLabel('할 일 제목').fill(title);
  await page.getByRole('button', { name: '할 일 저장' }).click();
  await expect(page.getByRole('listitem', { name: `${title} 일정`, exact: true })).toBeVisible();
}

async function moveLastTodoBetweenFirstTwo(
  page: import('@playwright/test').Page,
  cards: import('@playwright/test').Locator,
) {
  await expect(cards).toHaveCount(5);
  const before = await cards.evaluateAll((elements) =>
    elements.map((element) => element.getAttribute('aria-label')));
  const sourceLabel = before[4]!;
  const source = page.getByRole('listitem', { name: sourceLabel, exact: true });
  const secondTitle = before[1]!.replace(/ 일정$/, '');
  const slot = page.getByLabel(`${secondTitle} 일정 앞에 놓기`, { exact: true });

  const [response] = await Promise.all([
    page.waitForResponse((candidate) =>
      candidate.url().includes('/api/calendar-items/reorder')
      && candidate.request().method() === 'POST'),
    source.dragTo(slot),
  ]);
  expect(response.status()).toBe(204);
  await expect(cards).toHaveCount(5);
  await expect.poll(async () => cards.evaluateAll((elements) =>
    elements.map((element) => element.getAttribute('aria-label'))))
    .toEqual([before[0], sourceLabel, before[1], before[2], before[3]]);
}

test('drops the fifth Todo on the guidance text in month and week views', async ({ page }) => {
  await signUp(page);
  for (let index = 1; index <= 5; index += 1) await createTodo(page, `다섯 항목 ${index}`);
  await page.waitForTimeout(500);

  await moveLastTodoBetweenFirstTwo(page, page.locator('.today-panel .today-item'));
  await page.getByRole('button', { name: '주간 확대' }).click();
  await moveLastTodoBetweenFirstTwo(page, page.locator('.week-todo-column .today-item'));
});

test('reorders Todo cards with a native browser drag gesture', async ({ page }) => {
  await signUp(page);
  await createTodo(page, '드래그 첫 번째');
  await createTodo(page, '드래그 두 번째');

  const first = page.getByRole('listitem', { name: '드래그 첫 번째 일정', exact: true });
  const second = page.getByRole('listitem', { name: '드래그 두 번째 일정', exact: true });
  const secondBounds = await second.boundingBox();
  expect(secondBounds).not.toBeNull();
  await first.dragTo(second, {
    targetPosition: { x: secondBounds!.width / 2, y: secondBounds!.height - 4 },
  });

  await expect.poll(async () => page.locator('.today-item').allTextContents())
    .toEqual(expect.arrayContaining(['드래그 두 번째미분류•기타오늘 마감⠿', '드래그 첫 번째미분류•기타오늘 마감⠿']));
  await expect(page.locator('.today-item').nth(0)).toContainText('드래그 두 번째');
  await expect(page.locator('.today-item').nth(1)).toContainText('드래그 첫 번째');
});

test('adds a custom Todo color and keeps it in the user palette', async ({ page }) => {
  await signUp(page);
  await createTodo(page, '색상 검증');
  await page.getByRole('button', { name: '색상 검증 일정 열기' }).click();

  await page.getByRole('button', { name: '커스텀 색상 추가' }).click();
  await page.getByLabel('HEX 색상').fill('#7C3AED');
  await page.getByRole('button', { name: '색상 추가', exact: true }).click();

  await expect(page.getByRole('radio', { name: '#7C3AED 색상' })).toBeVisible();
});
