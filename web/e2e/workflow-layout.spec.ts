import { expect, test, type Page } from '@playwright/test';
import { runSample } from './runSample';

async function checkLayout(page: Page) {
  const footer = page.locator('.portal-footer');
  const sheet = page.locator('.portal-sheet');
  const table = page.locator('.review-grid, .decision-scroll');
  await expect(footer.getByRole('button').last()).toBeInViewport({ ratio: 1 });
  await expect(table).toBeInViewport({ ratio: 1 });
  const bounds = (await table.boundingBox())!;
  const actions = (await footer.boundingBox())!;
  expect(bounds.y + bounds.height).toBeLessThanOrEqual(actions.y);
  expect(actions.y + actions.height).toBeCloseTo(page.viewportSize()!.height, 0);
  expect(await sheet.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
    page.viewportSize()!.width,
  );
  return bounds;
}

test('核对与测算页的表格在桌面端对齐，窄屏底栏也不遮挡表格', async ({ page }) => {
  const desktop = { width: 1366, height: 768 };
  const mobile = { width: 390, height: 844 };
  await page.setViewportSize(desktop);
  await page.goto('/data-preparation');
  await expect(page.locator('.dispatch-step')).toHaveCount(0);
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await expect(page.getByText('50 票可测算')).toBeVisible();
  await expect(page.locator('.dispatch-step')).toHaveCount(3);
  await expect(page.locator('.dispatch-step:is(a,button)')).toHaveCount(0);
  await page.locator('.dispatch-step').last().click();
  await expect(page).toHaveURL(/order-verification/);
  const review = await checkLayout(page);
  await page.setViewportSize(mobile);
  await checkLayout(page);
  const rail = page.getByLabel('横向滚动订单明细');
  await expect(rail).toBeInViewport({ ratio: 1 });
  await rail.press('End');
  await expect
    .poll(() => page.locator('.review-grid .ant-table-header').evaluate((el) => el.scrollLeft))
    .toBeGreaterThan(0);
  await runSample(page);
  await expect(page.locator('.freight-total')).toContainText('¥');
  await checkLayout(page);
  await page.setViewportSize({ width: 800, height: 844 });
  await checkLayout(page);
  await page.setViewportSize(desktop);
  const results = await checkLayout(page);
  expect(results.y).toBeLessThanOrEqual(review.y + 1);
  expect(results.x).toBeCloseTo(review.x, 0);
  expect(results.width).toBeCloseTo(review.width, 0);
});
