import { expect, test, type Page } from '@playwright/test';
import { exitSample } from './formal-workspace';

test.beforeEach(exitSample);

async function pauseRequest(page: Page, path: string) {
  let resume!: () => void;
  const gate = new Promise<void>((resolve) => {
    resume = resolve;
  });
  await page.route(
    path,
    async (route) => {
      await gate;
      await route.fallback();
    },
    { times: 1 },
  );
  return resume;
}

test('路由和配置加载使用装箱动效，读取批次时仍可配置发运', async ({ page }) => {
  await page.goto('/');
  const showPage = await pauseRequest(page, '**/assets/DataPreparationPage-*.js');
  const showForm = await pauseRequest(page, '**/api/v1/datasets');
  const showReports = await pauseRequest(page, '**/api/v1/reports');
  await page.getByRole('link', { name: /临床冷链智能装箱/ }).click();
  await expect(page.locator('.packing-notice svg')).toHaveCSS('opacity', '1');
  await expect(page.locator('#packing-box .packing-cargo')).toHaveCSS(
    'animation-name',
    'packing-drop',
  );
  showPage();
  const loading = page.locator('.packing-loading');
  await expect(loading).toContainText('正在读取发运配置');
  await expect(loading.locator('use')).toHaveAttribute('href', '#packing-box');
  showForm();
  await expect(page.locator('.prep-recent .packing-loader')).toContainText('正在读取已确认');
  await expect(page.locator('.prep-upload')).toBeEnabled();
  await expect(page.locator('.prep-empty')).toHaveCount(0);
  showReports();
  await expect(page.locator('.packing-loader')).toHaveCount(0);
});

test('下载时位置不变，保留模板文件名，导入出错后恢复操作', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/data-preparation');
  const template = page.getByRole('link', { name: /下载订单模板/ });
  await expect(template).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
  const before = await template.boundingBox();
  const resume = await pauseRequest(page, '**/api/v1/orders/template');
  const download = page.waitForEvent('download');
  await template.click();
  await expect(template).toHaveAttribute('aria-busy', 'true');
  await expect(template.locator('.packing-loader svg')).toBeVisible();
  await expect(page.locator('#packing-box .packing-cargo')).toHaveCSS('animation-name', 'none');
  expect(await template.boundingBox()).toEqual(before);
  resume();
  expect((await download).suggestedFilename()).toBe('待分析订单信息模板.xlsx');
  await expect(template).toHaveAttribute('aria-busy', 'false');

  await page.route('**/api/v1/orders/import*', (route) =>
    route.fulfill({
      status: 422,
      json: { code: 'INVALID_FILE', message: '请核对订单文件' },
    }),
  );
  const release = await pauseRequest(page, '**/api/v1/orders/import*');
  await page.locator('.dispatch-form input[type=file]').setInputFiles({
    name: 'empty.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(''),
  });
  const box = page.locator('.prep-drop');
  const submit = page.getByRole('button', { name: '确认提交', exact: true });
  await expect(page.getByText('empty.csv')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
  await submit.click();
  await expect(box.locator('.packing-loader')).toContainText('正在导入订单明细');
  await expect(submit).toBeDisabled();
  release();
  await expect(page.getByText('请核对订单文件')).toBeVisible();
  await expect(box.locator('.packing-loader')).toHaveCount(0);
  await expect(submit).toBeEnabled();
  await expect(page.getByRole('button', { name: '更换文件' })).toBeEnabled();
  await page.getByRole('button', { name: '移除文件' }).click();
  await expect(page.getByText('请核对订单文件')).toHaveCount(0);
  await expect(page.locator('.prep-upload')).toBeEnabled();
});

test('拖放多表订单先等待确认，只提交用户选定的工作表', async ({ page }) => {
  const requests: (string | null)[] = [];
  await page.route('**/api/v1/orders/import*', (route) => {
    const sheet = new URL(route.request().url()).searchParams.get('sheet');
    requests.push(sheet);
    if (sheet) return route.fulfill({ json: { imported: 0 } });
    return route.fulfill({
      status: 422,
      json: {
        code: 'SHEET_REQUIRED',
        message: '请选择要导入的工作表',
        details: ['订单甲', '订单乙'].map((value) => ({ field: 'sheet', value })),
      },
    });
  });
  await page.goto('/data-preparation');
  const transfer = await page.evaluateHandle(() => {
    const files = new DataTransfer();
    files.items.add(new File(['orders'], '多表订单.xlsx'));
    return files;
  });
  const box = page.locator('.prep-drop');
  await box.dispatchEvent('dragover', { dataTransfer: transfer });
  await box.dispatchEvent('drop', { dataTransfer: transfer });
  await expect(box).toContainText('多表订单.xlsx');
  const submit = page.getByRole('button', { name: '确认提交', exact: true });
  await expect(submit).toBeEnabled();
  expect(requests).toEqual([]);
  await submit.click();
  const dialog = page.getByRole('dialog', { name: '选择要导入的工作表' });
  await expect(dialog).toBeVisible();
  expect(requests).toEqual([null]);
  await dialog.getByRole('button', { name: '订单乙' }).click();
  await expect.poll(() => requests).toEqual([null, '订单乙']);
});
