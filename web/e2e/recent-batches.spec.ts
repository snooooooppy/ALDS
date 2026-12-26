import { expect, test } from '@playwright/test';
import { exitSample } from './formal-workspace';

test.beforeEach(exitSample);

test('已确认批次首屏展示三条，滚动续载并支持失败重试', async ({ page }) => {
  const requests: number[] = [];
  await page.route('**/api/v1/reports*', async (route) => {
    const end = Number(new URL(route.request().url()).searchParams.get('before') ?? 7);
    requests.push(end);
    if (requests.length === 2) return route.fulfill({ status: 500, json: {} });
    const start = Math.max(0, end - 3);
    await route.fulfill({
      headers: start ? { 'X-Reports-Before': String(start) } : {},
      json: Array.from({ length: end - start }, (_, i) => ({
        simulation_id: 'batch-' + (end - i),
        origin: '苏州',
        destination: '上海',
        cost: { current: '128.00' },
        order_ids: ['A'],
        boxes: [{ supplier: '示例承运商', count: 1 }],
        committed_at: '2026-12-19T09:00:00Z',
      })),
    });
  });
  await page.goto('/data-preparation');
  const list = page.getByRole('region', { name: '近期已确认' });
  const rows = list.locator('.dispatch-batch');
  const scroll = () => list.evaluate((el) => (el.scrollTop = el.scrollHeight));
  await expect(rows).toHaveCount(3);
  await expect(rows.last()).toContainText('batch-5');
  await expect
    .poll(() => list.evaluate((el) => el.scrollHeight - el.clientHeight))
    .toBeGreaterThan(0);
  const height = await list.evaluate((el) => el.clientHeight);
  expect(requests).toEqual([7]);
  await scroll();
  await list.getByRole('button', { name: '读取失败，点击重试' }).click();
  await expect(rows).toHaveCount(6);
  await scroll();
  await expect(rows).toHaveCount(7);
  await scroll();
  await expect(rows.last()).toContainText('batch-1');
  await expect(list.locator('.batch-more')).toHaveCount(0);
  expect(await list.evaluate((el) => el.clientHeight)).toBe(height);
  expect(requests).toEqual([7, 4, 4, 1]);
});

test('近期报表可用键盘选择下载，无剩余订单时不显示该文件', async ({ page }) => {
  await page.route('**/api/v1/reports', (route) =>
    route.fulfill({
      json: [
        {
          simulation_id: 'book-001',
          batch_number: 'ORD-001',
          origin: '苏州',
          destination: '上海',
          cost: { current: '128.00' },
          order_ids: ['A'],
          boxes: [{ supplier: '示例承运商', count: 1 }],
          files: ['simulation', 'appointment'],
        },
      ],
    }),
  );
  await page.route('**/api/v1/reports/book-001/simulation', (route) =>
    route.fulfill({
      headers: { 'Content-Disposition': 'attachment; filename="simulation.xlsx"' },
      contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      body: 'example',
    }),
  );
  await page.goto('/data-preparation');
  const trigger = page.getByRole('button', { name: '下载文件' });
  await trigger.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('menuitem', { name: '全部下载 ZIP' })).toBeFocused();
  await expect(page.getByRole('menuitem', { name: '剩余订单' })).toHaveCount(0);
  await page.keyboard.press('ArrowDown');
  await expect(page.getByRole('menuitem', { name: '模拟与比价结果' })).toBeFocused();
  const [file] = await Promise.all([page.waitForEvent('download'), page.keyboard.press('Enter')]);
  expect(file.suggestedFilename()).toBe('simulation.xlsx');
});
