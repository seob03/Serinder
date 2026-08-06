import { expect, test, type Page, type Route } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await mockApi(page);
});

test('moves between calendar, notice, AI, and integration workspaces', async ({ page }) => {
  await page.goto('/');

  const navigation = page.getByRole('navigation', { name: '주 작업공간' });
  await expect(page.getByRole('heading', { name: '내 캘린더' })).toBeVisible();
  await expect(navigation.getByRole('button', { name: '캘린더' })).toHaveAttribute('aria-current', 'page');

  await navigation.getByRole('button', { name: '공지' }).click();
  await expect(page.getByRole('heading', { name: '공지 모음', level: 1 })).toBeVisible();
  await page.getByRole('button', { name: '읽지 않음' }).click();
  await expect(page.getByRole('button', { name: /팀 프로젝트 1차 제출/ }).first()).toBeVisible();

  await navigation.getByRole('button', { name: 'Serinder AI' }).click();
  await expect(page.getByRole('heading', { name: 'Serinder AI', level: 1 })).toBeVisible();
  await page.getByLabel('Serinder AI 질문').fill('운영체제 과제 제출 형식이 뭐야?');
  await page.getByRole('button', { name: '질문 보내기' }).click();
  await expect(page.getByText('PDF와 소스 코드를 제출해야 해요.')).toBeVisible();

  await page.getByRole('button', { name: '일정 Agent' }).click();
  await page.getByLabel('운영체제').check();
  await page.getByLabel('Agent에게 요청할 내용').fill('다음 주 과제 우선순위를 정리해줘');
  await page.getByRole('button', { name: '계획 미리보기' }).click();
  await expect(page.getByRole('region', { name: 'Agent 계획 미리보기' })).toContainText('실행하지 않는 미리보기');

  await page.getByRole('button', { name: '연동 관리' }).click();
  await expect(page.getByRole('heading', { name: '연동 관리', level: 1 })).toBeVisible();
  await page.getByRole('button', { name: '검색 자료 가져오기 열기' }).click();
  await expect(page.getByRole('dialog')).toContainText('검색 자료 가져오기');
});

test('turns the global rail into a fixed bottom navigation on small screens', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');

  const rail = page.locator('.app-rail');
  await expect(rail).toBeVisible();
  await expect(rail).toHaveCSS('position', 'fixed');
  await expect(rail).toHaveCSS('bottom', '0px');

  await page.getByRole('navigation', { name: '주 작업공간' })
    .getByRole('button', { name: '공지' }).click();
  await expect(page.getByRole('heading', { name: '공지 모음', level: 1 })).toBeVisible();
  await expect(page.locator('.notice-content-grid')).toHaveCSS('grid-template-columns', /^\d+(?:\.\d+)?px$/);
});

async function mockApi(page: Page) {
  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    if (!pathname.startsWith('/api/')) return route.continue();
    if (pathname === '/api/auth/me') return json(route, { id: 'user-1', email: 'student@serinder.dev' });
    if (pathname === '/api/courses') return json(route, []);
    if (pathname === '/api/todo-colors') return json(route, [
      { id: 'burgundy', label: '기본 색상 1', color: '#7B2336', displayOrder: 0 },
      { id: 'blue', label: '기본 색상 2', color: '#2563EB', displayOrder: 1 },
    ]);
    if (pathname === '/api/todo-folders') return json(route, []);
    if (pathname === '/api/recurring-schedules') return json(route, []);
    if (pathname === '/api/calendar-items/library') return json(route, []);
    if (pathname === '/api/calendar-items') return json(route, []);
    if (pathname === '/api/calendar-subscriptions') return json(route, { configured: false });
    if (pathname === '/api/ai/questions') return json(route, {
      answer: 'PDF와 소스 코드를 제출해야 해요.',
      sources: [{
        courseName: '운영체제',
        title: '과제 2 안내',
        url: 'https://ecampus.sejong.ac.kr/mod/assign/view.php?id=123',
      }],
    });
    if (pathname === '/api/auth/csrf') return json(route, { token: 'csrf-token' });
    return json(route, {});
  });
}

function json(route: Route, body: unknown) {
  return route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify(body),
  });
}
