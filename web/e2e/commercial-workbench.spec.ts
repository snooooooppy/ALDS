import { expect, test } from '@playwright/test';
import { execFileSync } from 'node:child_process';

test('商业化读取异常可重试，下载失败可原处重试', async ({ page }) => {
  await page.route('**/commercial/api/v1/workspace', (route) => route.fulfill({ status: 503 }), {
    times: 1,
  });
  await page.goto('/commercial/');
  await expect(page.getByRole('alert')).toContainText('批次服务未连接');
  await page.getByRole('button', { name: '重新连接' }).click();
  const template = page.getByRole('link', { name: '下载订单模板' });
  await page.route('**/commercial/api/v1/template', (route) => route.fulfill({ status: 500 }), {
    times: 1,
  });
  await template.click();
  await expect(page.getByRole('alert')).toContainText('下载失败');
  const download = page.waitForEvent('download');
  await template.click();
  expect((await download).suggestedFilename()).toContain('.xlsx');
  await expect(page.getByRole('alert')).toHaveCount(0);
});

test('商业化手机拖放校验、逐行定位和过滤保留核对内容', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' });
  await page.goto('/commercial/');
  const zone = page.locator('.drop-zone');
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const transfer = await page.evaluateHandle(() => {
    const files = new DataTransfer();
    files.items.add(new File(['test'], 'test.txt'));
    return files;
  });
  await zone.dispatchEvent('dragover', { dataTransfer: transfer });
  await expect(zone).toContainText('松开以导入订单');
  await zone.dispatchEvent('drop', { dataTransfer: transfer });
  await expect(page.getByRole('alert')).toContainText('XLSX');
  await button('关闭提示').click();
  await expect(page.getByRole('alert')).toHaveCount(0);

  await button('＋ 手工录入').click();
  const order = page.getByLabel('原单号', { exact: true });
  await order.fill('A202');
  await page.getByLabel('已核对原单与完整外箱数').check();
  for (let i = 0; i < 4; i++) await button('＋ 手工录入').click();
  await order.fill('A099');
  await button('上一行').click();
  await button('下一行').click();
  await expect(order).toHaveValue('A099');
  const active = page.locator('.line-list button[aria-pressed=true]');
  await expect(active).toBeInViewport({ ratio: 0.95 });
  await page.getByLabel('仅看待核对').check();
  await expect(page.locator('.line-list button')).toHaveCount(4);
  await page.getByLabel('仅看待核对').uncheck();
  await button('上一行').click();
  await expect(order).toHaveValue('A202');
  expect(await page.evaluate(() => document.body.scrollWidth <= window.innerWidth)).toBeTruthy();
});

test('商业化调度未保存输入在收起复核、查看快照和历史版本后仍保留', async ({ page }) => {
  await page.goto('/commercial/');
  const click = (name: string) => page.getByRole('button', { name, exact: true }).click();
  await click('载入示例');
  await click('整批比价');
  await expect(page.getByText('推荐冷链车')).toBeVisible();
  await click('进入调度复核');
  const actual = page.getByLabel('实托 1:S01');
  await actual.fill('3');
  await click('收起复核');
  await click('继续调度复核');
  await expect(actual).toHaveValue('3');
  await click('主数据');
  await page.getByLabel('搜索主数据').fill('DEMO-01');
  await expect(page.getByRole('table', { name: '产品主数据' }).locator('tbody tr')).toHaveCount(1);
  await expect(page.getByLabel('物料编码 第1行')).toBeDisabled();
  await expect(page.getByRole('button', { name: '导入 Excel' })).toHaveCount(0);
  await click('历史版本');
  await expect(page.getByLabel('搜索历史版本')).toBeVisible();
  await click('发运批次');
  await expect(actual).toHaveValue('3');
  await expect(page.getByText('推荐冷链车')).toBeVisible();
});

test('商业化主数据下载、校验、撤销和保存', async ({ page }, info) => {
  await page.goto('/commercial/');
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  await button('主数据').click();
  const downloaded = page.waitForEvent('download');
  await page.getByRole('link', { name: '下载主数据模板' }).click();
  const path = info.outputPath('masters.xlsx');
  await (await downloaded).saveAs(path);
  const file = page.getByLabel('选择主数据文件');
  await file.setInputFiles(path);
  await expect(page.getByRole('alert')).toContainText('没有可导入的主数据');
  await expect(button('保存主数据')).toBeDisabled();
  execFileSync('uv', [
    'run',
    'python',
    '-c',
    'import sys,openpyxl; p=sys.argv[1]; b=openpyxl.load_workbook(p); b["仓库"].append(["ZZ","测试新仓","南京"]); b.save(p)',
    path,
  ]);
  await file.setInputFiles(path);
  await expect(page.getByText(/仓库新增 1 条/)).toBeVisible();
  await expect(button('导入 Excel')).toBeDisabled();
  await button('撤销更改').click();
  await expect(button('导入 Excel')).toBeEnabled();
  await file.setInputFiles(path);
  await button('保存主数据').click();
  await expect(page.getByText(/已保存主数据/)).toBeVisible();
  await page.reload();
  await button('主数据').click();
  await button('仓库').click();
  await expect(page.locator('input[value="测试新仓"]')).toBeVisible();
});
