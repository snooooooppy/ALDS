import { expect, test } from '@playwright/test';
import { exitSample } from './formal-workspace';

test.beforeEach(exitSample);

test('窄屏深色门户支持键盘进入和减少动态效果', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 700 });
  await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' });
  await page.goto('/');
  const clinical = page.getByRole('link', { name: /临床冷链智能装箱/ });
  await clinical.focus();
  await expect(clinical.getByText('进入工作台')).toBeInViewport({ ratio: 1 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
  expect(await clinical.evaluate((el) => el.getAnimations({ subtree: true }).length)).toBe(0);
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/data-preparation$/);
});

test('passes the dispatch city and selected carriers to simulation settings', async ({ page }) => {
  await page.route('**/v1/datasets', async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        suppliers: ['承运商甲', '承运商乙'],
        order_summary: { filename: '测试.xlsx', row_count: 1, ticket_count: 1, revision: 1 },
      },
    });
  });
  await page.route('**/v1/orders', (route) =>
    route.fulfill({
      json: {
        rows: [
          {
            qty: 1,
            plan_id: 'P1',
            center_id: 'C',
            center_sap: '1',
            zone_raw: '2-8℃',
            drug_sap: '01',
            drug_name: 'A',
            hospital_city: '上海',
            hospital_address: '',
            arrival_time: '',
            unit: '盒',
            hospital_name: '医院',
            submitter: '张',
          },
        ],
        filename: '测试.xlsx',
        revision: 1,
      },
    }),
  );
  await page.goto('/data-preparation');
  await page.getByLabel(/发货始发仓/).selectOption('上海');
  await page.getByLabel('选择参选供应商').click();
  await page.locator('label').filter({ hasText: '承运商乙' }).click();
  await expect(page.getByText('已选 1 家')).toBeVisible();
  await expect(page.getByText('测试.xlsx')).toHaveCount(0);
  await page.route('**/v1/orders/import*', (route) => route.fulfill({ json: { imported: 1 } }));
  const choose = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: /选择文件并导入/ }).click();
  await (
    await choose
  ).setFiles({ name: '本次上传.csv', mimeType: 'text/csv', buffer: Buffer.from('P1') });
  await expect(page.locator('.file-info')).toContainText('上海市');
  await expect(page.locator('.file-info')).toContainText('承运商甲');
  await expect(page.locator('.file-info')).not.toContainText('承运商乙');
});
