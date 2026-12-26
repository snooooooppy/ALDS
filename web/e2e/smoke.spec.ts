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

test('选择和更换订单只保留待提交文件，确认时使用当前始发仓和参选供应商', async ({ page }) => {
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
  const uploads: { query: URLSearchParams; body: string | null }[] = [];
  await page.route('**/v1/orders/import*', (route) => {
    const request = route.request();
    uploads.push({ query: new URL(request.url()).searchParams, body: request.postData() });
    return route.fulfill({ json: { imported: 1 } });
  });
  await page.goto('/data-preparation');
  const select = page.getByRole('button', { name: /选择文件/ });
  const submit = page.getByRole('button', { name: '确认提交', exact: true });
  await expect(select).toBeEnabled();
  await expect(page.getByText('测试.xlsx')).toHaveCount(0);
  const initial = { name: '旧订单.csv', mimeType: 'text/csv', buffer: Buffer.from('P0') };
  const chooser = page.waitForEvent('filechooser');
  await select.click();
  await (await chooser).setFiles(initial);
  await expect(page.getByText(initial.name)).toBeVisible();
  await expect(submit).toBeEnabled();
  await page.getByRole('button', { name: '移除文件' }).click();
  await expect(page.getByText(initial.name)).toHaveCount(0);
  await expect(select).toBeEnabled();
  await page.locator('#dispatch-order-upload').setInputFiles(initial);
  const replace = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '更换文件' }).click();
  await (
    await replace
  ).setFiles({ name: '本次上传.csv', mimeType: 'text/csv', buffer: Buffer.from('P1') });
  await expect(page.getByText(initial.name)).toHaveCount(0);
  await expect(page.getByText('本次上传.csv')).toBeVisible();
  await page.getByLabel(/发货始发仓/).selectOption('上海');
  await page.getByLabel('选择参选供应商').click();
  await page.locator('label').filter({ hasText: '承运商乙' }).click();
  await page.keyboard.press('Escape');
  await expect(page.getByText('已选 1 家')).toBeVisible();
  await expect(page).toHaveURL(/\/data-preparation$/);
  expect(uploads).toHaveLength(0);
  await submit.click();
  await expect(page).toHaveURL(/\/order-verification$/);
  expect(uploads).toHaveLength(1);
  expect(uploads[0].query.get('origin')).toBe('上海');
  expect(uploads[0].query.getAll('supplier')).toEqual(['承运商甲']);
  expect(uploads[0].body).toContain('filename="本次上传.csv"');
  await expect(page.locator('.file-info')).toContainText('上海市');
  await expect(page.locator('.file-info')).toContainText('承运商甲');
  await expect(page.locator('.file-info')).not.toContainText('承运商乙');
});
