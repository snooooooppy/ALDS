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

test('跨页签保存定位至第 2 页的问题报价，同时保留箱型输入', async ({ page }) => {
  await page.goto('/master-data#quotes');
  await page.locator('.mc-pager .ant-pagination-item-2').click();
  const price = page.getByLabel('价格（元/箱） 第21行', { exact: true });
  await price.fill('1.12345');
  await page
    .getByRole('link', { name: /箱型规格/ })
    .first()
    .click();
  const box = page.getByLabel('长（mm） 第1行', { exact: true });
  await box.fill('372');
  await page.getByRole('button', { name: /保存全部更改/ }).click();
  await expect(page.getByRole('alert')).toContainText('供应商报价有 1 行需要修正');
  const issue = page.locator('.mc-table input[aria-invalid=true]').first();
  await expect(issue).toHaveValue('1.12345');
  await expect(issue).toBeFocused();
  await page
    .getByRole('link', { name: /箱型规格/ })
    .first()
    .click();
  await expect(box).toHaveValue('372');
});

test('主数据可见区域跨行粘贴、整批撤销和边界保护', async ({ page }) => {
  await page.goto('/master-data#quotes');
  const price = (index: number) =>
    page.getByLabel('价格（元/箱） 第' + index + '行', { exact: true });
  const original = await Promise.all([price(1).inputValue(), price(2).inputValue()]);
  const paste = async (text: string) => {
    await price(1).focus();
    await price(1).evaluate((el, text) => {
      const data = new DataTransfer();
      data.setData('text/plain', text);
      el.dispatchEvent(
        new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data }),
      );
    }, text);
  };
  await paste('167.23\n154.31');
  await expect(price(1)).toHaveValue('167.23');
  await expect(price(2)).toHaveValue('154.31');
  await page.keyboard.press('Control+z');
  await expect(price(1)).toHaveValue(original[0]);
  await expect(price(2)).toHaveValue(original[1]);
  await paste('111\t112\t113');
  await expect(page.getByText(/粘贴超出当前页可见范围/)).toBeVisible();
  await expect(price(1)).toHaveValue(original[0]);
  await page.getByRole('button', { name: '知道了' }).click();
  await expect(page.locator('.ant-modal-confirm')).toHaveCount(0);
  await price(1).focus();
  await page.keyboard.press('Enter');
  await expect(price(2)).toBeFocused();
  await price(2).fill('99.95');
  await page.keyboard.press('Escape');
  await expect(price(2)).toHaveValue(original[1]);
  await page.getByLabel('每页条数', { exact: true }).selectOption('50');
  await expect(price(50)).toBeVisible();
  await page.reload();
  await expect(price(50)).toBeVisible();
  await page.getByRole('button', { name: '恢复默认布局' }).click();
  await expect(price(21)).toHaveCount(0);
});
