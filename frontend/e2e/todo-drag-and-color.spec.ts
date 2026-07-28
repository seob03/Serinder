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

async function moveThirdTodoBetweenFourthAndFifth(
  page: import('@playwright/test').Page,
  cards: import('@playwright/test').Locator,
) {
  await expect(cards).toHaveCount(5);
  const before = await cards.evaluateAll((elements) =>
    elements.map((element) => element.getAttribute('aria-label')));
  const sourceLabel = before[2]!;
  const source = page.getByRole('listitem', { name: sourceLabel, exact: true });
  const fifthTitle = before[4]!.replace(/ 일정$/, '');
  const slot = page.getByLabel(`${fifthTitle} 일정 앞에 놓기`, { exact: true });

  await source.scrollIntoViewIfNeeded();
  const sourceBounds = await source.boundingBox();
  expect(sourceBounds).not.toBeNull();
  await page.mouse.move(
    sourceBounds!.x + sourceBounds!.width / 2,
    sourceBounds!.y + sourceBounds!.height / 2,
  );
  await page.mouse.down();
  await page.mouse.move(
    sourceBounds!.x + sourceBounds!.width / 2 + 12,
    sourceBounds!.y + sourceBounds!.height / 2 + 12,
    { steps: 4 },
  );
  await expect(source).toHaveAttribute('data-drag-source', 'true');
  const slotBounds = await slot.boundingBox();
  expect(slotBounds).not.toBeNull();
  await page.mouse.move(
    slotBounds!.x + slotBounds!.width / 2,
    slotBounds!.y + slotBounds!.height / 2,
    { steps: 4 },
  );
  await expect(slot).toHaveAttribute('data-gap-open', 'true');
  const openSlotBounds = await slot.boundingBox();
  expect(openSlotBounds).not.toBeNull();
  await page.mouse.move(
    openSlotBounds!.x + openSlotBounds!.width / 2,
    openSlotBounds!.y + openSlotBounds!.height / 2,
  );

  const responsePromise = page.waitForResponse((candidate) =>
    candidate.url().includes('/api/calendar-items/reorder')
    && candidate.request().method() === 'POST');
  await page.mouse.up();
  const response = await responsePromise;
  expect(response.status()).toBe(204);
  await expect(cards).toHaveCount(5);
  await expect.poll(async () => cards.evaluateAll((elements) =>
    elements.map((element) => element.getAttribute('aria-label'))))
    .toEqual([before[0], before[1], before[3], sourceLabel, before[4]]);
}

test('opens a live gap and moves the third Todo between fourth and fifth in month view', async ({ page }) => {
  await signUp(page);
  for (let index = 1; index <= 5; index += 1) await createTodo(page, `다섯 항목 ${index}`);
  await page.waitForTimeout(500);

  await moveThirdTodoBetweenFourthAndFifth(page, page.locator('.today-panel .today-item'));
});

test('opens a live gap and moves the third Todo between fourth and fifth in week view', async ({ page }) => {
  await signUp(page);
  for (let index = 1; index <= 5; index += 1) await createTodo(page, `주간 항목 ${index}`);
  await page.waitForTimeout(500);

  await page.getByRole('button', { name: '주간 확대' }).click();
  await moveThirdTodoBetweenFourthAndFifth(page, page.locator('.week-todo-column .today-item'));
});

test('opens one stable home gap without a full-card jump', async ({ page }) => {
  await signUp(page);
  for (let index = 1; index <= 4; index += 1) await createTodo(page, `원래 자리 ${index}`);

  const cards = page.locator('.today-panel .today-item');
  await expect(cards).toHaveCount(4);
  const source = cards.nth(1);
  const following = cards.nth(2);
  const sourceBounds = await source.boundingBox();
  expect(sourceBounds).not.toBeNull();

  await page.mouse.move(
    sourceBounds!.x + sourceBounds!.width / 2,
    sourceBounds!.y + sourceBounds!.height / 2,
  );
  await page.mouse.down();
  await page.mouse.move(
    sourceBounds!.x + sourceBounds!.width / 2 + 12,
    sourceBounds!.y + sourceBounds!.height / 2 + 12,
    { steps: 3 },
  );

  await expect(source).toHaveAttribute('data-drag-source', 'true');
  await expect(page.locator('.today-panel .today-drop-slot[data-suppressed="true"]')).toHaveCount(1);
  await expect(page.locator('.today-panel .today-drop-slot[data-gap-open="true"]')).toHaveCount(1);

  const positions: number[] = [];
  for (const wait of [0, 30, 60, 120]) {
    if (wait) await page.waitForTimeout(wait);
    positions.push((await following.boundingBox())!.y);
  }
  expect(Math.max(...positions) - Math.min(...positions))
    .toBeLessThan(sourceBounds!.height * 0.35);

  await page.mouse.up();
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
