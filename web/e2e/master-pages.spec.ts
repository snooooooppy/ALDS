import { test, expect } from '@playwright/test';

test('报价按页读取，跨页更改和删除只提交差异', async ({ page }) => {
  const posted: unknown[] = [];
  const drafts: string[] = [];
  page.on('request', (req) => {
    if (req.url().includes('/drafts')) drafts.push(req.url());
  });
  await page.route('**/api/v1/master', async (route) => {
    const req = route.request();
    if (req.method() === 'GET') return route.continue();
    posted.push(req.postDataJSON());
    await route.fulfill({ status: 409, json: { code: 'STALE_DATA', message: '版本已变化' } });
  });

  const first = page.waitForResponse('**/api/v1/master/page');
  await page.goto('/master-data#quotes');
  expect((await (await first).json()).rows).toHaveLength(20);
  const grid = page.locator('.mc-pager');
  const second = page.waitForResponse(
    (r) => r.url().endsWith('/master/page') && r.request().postDataJSON().page === 1,
  );
  await grid.locator('.ant-pagination-item-2').click();
  expect((await (await second).json()).rows[0].id).toBe('quotes20');
  const price = page.getByLabel('价格（元/箱） 第21行', { exact: true });
  const edited = (await price.inputValue()) === '10' ? '11' : '10';
  await price.fill(edited);
  await grid.locator('.ant-pagination-item-1').click();
  await page.getByLabel('删除第1行', { exact: true }).click();
  await page
    .locator('.ant-modal-confirm')
    .last()
    .getByRole('button', { name: /确\s*定/ })
    .click();
  expect(posted).toEqual([]);
  expect(drafts).toEqual([]);
  await page.getByRole('button', { name: /保存全部更改/ }).click();
  await expect(page.getByText('版本已变化')).toBeVisible();
  expect(posted).toEqual([
    expect.objectContaining({
      data: {},
      quote_changes: {
        added: [],
        edits: { quotes0: null, quotes20: expect.objectContaining({ unit_price: edited }) },
      },
    }),
  ]);
  await expect(page.getByText('2 条未保存')).toBeVisible();
});
