import { expect, test } from '@playwright/test';

test('workbench shell loads the first step', async ({ page }) => {
  await page.goto('/');

  await expect(page.getByRole('heading', { name: '新建发运装箱与比价决策' })).toBeVisible();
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
            hospital_name: '医院',
            submitter: '张',
          },
        ],
        filename: '测试.xlsx',
        revision: 1,
      },
    }),
  );
  await page.goto('/');
  await page.getByLabel(/发货始发仓/).selectOption('上海');
  await page.getByLabel('选择参选供应商').click();
  await page.locator('label').filter({ hasText: '承运商乙' }).click();
  await expect(page.getByText('已选 1 家')).toBeVisible();
  await page.getByRole('link', { name: /订单明细核对/ }).click();
  await expect(page.locator('.file-info')).toContainText('上海市');
  await expect(page.locator('.file-info')).toContainText('承运商甲');
  await expect(page.locator('.file-info')).not.toContainText('承运商乙');
});
