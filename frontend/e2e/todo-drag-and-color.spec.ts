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

async function archiveTodo(page: import('@playwright/test').Page, title: string) {
  await page.getByRole('listitem', { name: `${title} 일정`, exact: true }).click({ button: 'right' });
  const responsePromise = page.waitForResponse((candidate) =>
    candidate.url().includes('/placement') && candidate.request().method() === 'PATCH');
  await page.getByRole('menuitem', { name: '보관' }).click();
  expect((await responsePromise).status()).toBe(200);
  await expect(page.getByRole('listitem', { name: title, exact: true })).toBeVisible();
}

async function moveThirdTodoAfterFifth(
  page: import('@playwright/test').Page,
  cards: import('@playwright/test').Locator,
) {
  await expect(cards).toHaveCount(5);
  const before = await cards.evaluateAll((elements) =>
    elements.map((element) => element.getAttribute('aria-label')));
  const sourceLabel = before[2]!;
  const source = page.getByRole('listitem', { name: sourceLabel, exact: true });
  const fifth = page.getByRole('listitem', { name: before[4]!, exact: true });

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
  const fifthBounds = await fifth.boundingBox();
  expect(fifthBounds).not.toBeNull();
  await page.mouse.move(
    fifthBounds!.x + fifthBounds!.width / 2,
    fifthBounds!.y + fifthBounds!.height / 2,
    { steps: 6 },
  );
  await page.mouse.move(
    fifthBounds!.x + fifthBounds!.width / 2,
    fifthBounds!.y + Math.min(8, fifthBounds!.height * 0.2),
    { steps: 3 },
  );
  await expect(page.locator('.today-drop-slot[data-gap-open="true"]')).toHaveCount(1);
  await expect(cards.nth(3)).toHaveAttribute('data-preview-shift', /-\d/);

  const responsePromise = page.waitForResponse((candidate) =>
    candidate.url().includes('/api/calendar-items/reorder')
    && candidate.request().method() === 'POST');
  await page.mouse.up();
  const response = await responsePromise;
  expect(response.status()).toBe(204);
  await expect(cards).toHaveCount(5);
  await expect.poll(async () => cards.evaluateAll((elements) =>
    elements.map((element) => element.getAttribute('aria-label'))))
    .toEqual([before[0], before[1], before[3], before[4], sourceLabel]);
  await expect(page.locator('.today-drop-slot[data-gap-open="true"]')).toHaveCount(0);
  await expect(page.locator('.today-item[data-drag-source="true"]')).toHaveCount(0);
  await expect.poll(async () => cards.evaluateAll((elements) =>
    elements.every((element) => element.getAttribute('data-preview-shift') === '0')))
    .toBe(true);
}

async function moveThirdTodoImmediatelyUpOneRow(
  page: import('@playwright/test').Page,
  cards: import('@playwright/test').Locator,
) {
  await expect(cards).toHaveCount(5);
  const before = await cards.evaluateAll((elements) =>
    elements.map((element) => element.getAttribute('aria-label')));
  const source = cards.nth(2);
  const target = cards.nth(1);
  await source.scrollIntoViewIfNeeded();
  const sourceBounds = await source.boundingBox();
  const targetBounds = await target.boundingBox();
  expect(sourceBounds).not.toBeNull();
  expect(targetBounds).not.toBeNull();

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

  const responsePromise = page.waitForResponse((candidate) =>
    candidate.url().includes('/api/calendar-items/reorder')
    && candidate.request().method() === 'POST');
  await page.mouse.move(
    targetBounds!.x + targetBounds!.width / 2,
    targetBounds!.y + targetBounds!.height / 2,
    { steps: 2 },
  );
  await page.mouse.up();
  const response = await responsePromise;
  expect(response.status()).toBe(204);
  await expect.poll(async () => cards.evaluateAll((elements) =>
    elements.map((element) => element.getAttribute('aria-label'))))
    .toEqual([before[0], before[2], before[1], before[3], before[4]]);
}

test('opens a live gap and moves the third Todo after the fifth in month view', async ({ page }) => {
  await signUp(page);
  for (let index = 1; index <= 5; index += 1) await createTodo(page, `다섯 항목 ${index}`);
  await page.waitForTimeout(500);

  await moveThirdTodoAfterFifth(page, page.locator('.today-panel .today-item'));
});

test('opens a live gap and moves the third Todo after the fifth in week view', async ({ page }) => {
  await signUp(page);
  for (let index = 1; index <= 5; index += 1) await createTodo(page, `주간 항목 ${index}`);
  await page.waitForTimeout(500);

  await page.getByRole('button', { name: '주간 확대' }).click();
  await moveThirdTodoAfterFifth(page, page.locator('.week-todo-column .today-item'));
});

test('immediately inserts the Todo one row upward in month view', async ({ page }) => {
  await signUp(page);
  for (let index = 1; index <= 5; index += 1) await createTodo(page, `월간 즉시 삽입 ${index}`);

  await moveThirdTodoImmediatelyUpOneRow(page, page.locator('.today-panel .today-item'));
});

test('immediately inserts the Todo one row upward in week view', async ({ page }) => {
  await signUp(page);
  for (let index = 1; index <= 5; index += 1) await createTodo(page, `주간 즉시 삽입 ${index}`);

  await page.getByRole('button', { name: '주간 확대' }).click();
  await moveThirdTodoImmediatelyUpOneRow(page, page.locator('.week-todo-column .today-item'));
});

test('keeps the insertion guide on the pointer during rapid vertical movement', async ({ page }) => {
  await signUp(page);
  for (let index = 1; index <= 5; index += 1) await createTodo(page, `포인터 정렬 ${index}`);

  const cards = page.locator('.today-panel .today-item');
  await expect(cards).toHaveCount(5);
  const source = cards.nth(2);
  const cardBounds = await cards.evaluateAll((elements) => elements.map((element) => {
    const bounds = element.getBoundingClientRect();
    return { top: bounds.top, bottom: bounds.bottom, x: bounds.x, width: bounds.width };
  }));
  const sourceBounds = await source.boundingBox();
  expect(sourceBounds).not.toBeNull();
  const x = sourceBounds!.x + sourceBounds!.width / 2;
  await page.mouse.move(x, sourceBounds!.y + sourceBounds!.height / 2);
  await page.mouse.down();
  await page.mouse.move(x + 12, sourceBounds!.y + sourceBounds!.height / 2 + 12, { steps: 4 });
  await expect(source).toHaveAttribute('data-drag-source', 'true');

  for (const pointerY of [
    cardBounds[1].top + 4,
    cardBounds[3].top + 4,
    cardBounds[0].bottom - 4,
    cardBounds[1].bottom - 4,
  ]) {
    await page.mouse.move(x, pointerY, { steps: 2 });
    const guide = await page.locator('.today-panel .today-drop-slot[data-active="true"]')
      .evaluateAll((elements) => elements.map((element) => {
        const bounds = element.getBoundingClientRect();
        return { top: bounds.top, bottom: bounds.bottom };
      }));
    expect(guide).toHaveLength(1);
    expect(pointerY).toBeGreaterThanOrEqual(guide[0].top - 1);
    expect(pointerY).toBeLessThanOrEqual(guide[0].bottom + 1);
  }

  await page.keyboard.press('Escape');
  await expect(source).toHaveAttribute('data-drag-source', 'false');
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
  await expect(page.locator('.today-panel .today-drop-slot[data-suppressed="true"]')).toHaveCount(4);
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

  await page.getByRole('button', { name: '기본 색상 1 색상 선택 열기' }).click();
  await page.getByRole('button', { name: '색상 추가' }).click();
  await page.getByLabel('색상 이름').fill('집중 학습');
  await page.getByLabel('HEX 색상').fill('#7C3AED');
  await page.getByRole('button', { name: '추가 완료' }).click();

  await expect(page.getByRole('option', { name: '집중 학습 색상 선택' })).toBeVisible();
});

test('reorders archived Todos with a live native drag source', async ({ page }) => {
  await signUp(page);
  for (let index = 1; index <= 3; index += 1) {
    const title = `보관 항목 ${index}`;
    await createTodo(page, title);
    await archiveTodo(page, title);
  }

  const cards = page.locator('.todo-library-root .sidebar-todo-list > li:not(.library-drop-slot)');
  await expect(cards).toHaveCount(3);
  const before = await cards.evaluateAll((elements) => elements.map((element) => element.getAttribute('aria-label')));
  const source = cards.nth(1);
  const target = cards.nth(2);
  const sourceBounds = await source.boundingBox();
  expect(sourceBounds).not.toBeNull();

  await page.mouse.move(sourceBounds!.x + sourceBounds!.width / 2, sourceBounds!.y + sourceBounds!.height / 2);
  await page.mouse.down();
  await page.mouse.move(sourceBounds!.x + sourceBounds!.width / 2 + 12,
    sourceBounds!.y + sourceBounds!.height / 2 + 12, { steps: 4 });
  await expect(source).toHaveAttribute('data-drag-source', 'true');

  const targetBounds = await target.boundingBox();
  expect(targetBounds).not.toBeNull();
  await page.mouse.move(targetBounds!.x + targetBounds!.width / 2,
    targetBounds!.y + targetBounds!.height - 4, { steps: 6 });
  await expect(page.locator('.todo-library-root .library-drop-slot[data-gap-open="true"]')).toHaveCount(1);

  const responsePromise = page.waitForResponse((candidate) =>
    candidate.url().includes('/placement') && candidate.request().method() === 'PATCH', { timeout: 5_000 });
  await page.mouse.up();
  expect((await responsePromise).status()).toBe(200);
  await expect.poll(async () => cards.evaluateAll((elements) =>
    elements.map((element) => element.getAttribute('aria-label'))))
    .toEqual([before[0], before[2], before[1]]);
});

test('moves an archived Todo back to the calendar with native drag and drop', async ({ page }) => {
  await signUp(page);
  await createTodo(page, '달력으로 이동');
  await archiveTodo(page, '달력으로 이동');

  const source = page.getByRole('listitem', { name: '달력으로 이동', exact: true });
  const target = page.locator('.day-cell.selected-day');
  const sourceBounds = await source.boundingBox();
  const targetBounds = await target.boundingBox();
  expect(sourceBounds).not.toBeNull();
  expect(targetBounds).not.toBeNull();

  await page.mouse.move(sourceBounds!.x + sourceBounds!.width / 2, sourceBounds!.y + sourceBounds!.height / 2);
  await page.mouse.down();
  await page.mouse.move(sourceBounds!.x + sourceBounds!.width / 2 + 12,
    sourceBounds!.y + sourceBounds!.height / 2 + 12, { steps: 4 });
  await expect(source).toHaveAttribute('data-drag-source', 'true');
  await page.mouse.move(targetBounds!.x + targetBounds!.width / 2,
    targetBounds!.y + targetBounds!.height / 2, { steps: 8 });

  const responsePromise = page.waitForResponse((candidate) =>
    candidate.url().includes('/placement') && candidate.request().method() === 'PATCH', { timeout: 5_000 });
  await page.mouse.up();
  expect((await responsePromise).status()).toBe(200);
  await expect(source).not.toBeVisible();
  await expect(page.getByRole('listitem', { name: '달력으로 이동 일정', exact: true })).toBeVisible();
});

test('keeps archived and scheduled Todo cards on the same tinted card surface', async ({ page }) => {
  await signUp(page);
  await createTodo(page, '카드 표면 비교');

  const scheduled = page.getByRole('listitem', { name: '카드 표면 비교 일정', exact: true });
  const scheduledStyle = await scheduled.evaluate((element) => {
    const style = getComputedStyle(element);
    return {
      backgroundColor: style.backgroundColor,
      borderTopColor: style.borderTopColor,
      borderTopWidth: style.borderTopWidth,
      borderLeftColor: style.borderLeftColor,
    };
  });
  expect(scheduledStyle.borderTopWidth).toBe('1px');

  await archiveTodo(page, '카드 표면 비교');
  const archived = page.getByRole('listitem', { name: '카드 표면 비교', exact: true });
  const archivedStyle = await archived.evaluate((element) => {
    const style = getComputedStyle(element);
    return {
      backgroundColor: style.backgroundColor,
      borderTopColor: style.borderTopColor,
      borderTopWidth: style.borderTopWidth,
      borderLeftColor: style.borderLeftColor,
    };
  });

  expect(archivedStyle).toEqual(scheduledStyle);
});
