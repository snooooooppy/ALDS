import { expect, test } from '@playwright/test';

test('商业化按原单核对外箱，锁定后重开并保留主数据快照', async ({ page }) => {
  await page.goto('/commercial/');
  const download = page.waitForEvent('download');
  await page.getByText('下载复核样例').click();
  const path = await (await download).path();
  await page.getByLabel('导入订单文件').setInputFiles({
    name: '上午.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: await (await import('node:fs/promises')).readFile(path!),
  });
  await expect(page.getByText('已读取 2 行', { exact: false })).toBeVisible();
  const checked = page.getByLabel('已核对原单与完整外箱数');
  await checked.check();
  await page.getByRole('button', { name: '保存草稿并校验' }).click();
  await expect(page.getByText('请核对完整外箱整数及单位')).toBeVisible();
  await expect(page.getByRole('button', { name: '确认并锁定批次' })).toBeDisabled();
  await page.getByLabel('数量', { exact: true }).fill('2');
  await page.getByLabel('单位', { exact: true }).fill('箱');
  await checked.check();
  await page.getByRole('button', { name: '保存草稿并校验' }).click();
  await expect(page.getByText(/共 2 行 .*2 个收货点/)).toBeVisible();
  page.once('dialog', (d) => d.accept());
  await page.getByRole('button', { name: '确认并锁定批次' }).click();
  await expect(page.getByText('批次已确认', { exact: false })).toBeVisible();
  await page.reload();
  await page.getByRole('button', { name: '历史版本', exact: false }).click();
  await page.getByRole('button', { name: '查看快照', exact: true }).first().click();
  await expect(page.getByLabel('数量', { exact: true })).toBeDisabled();
  await page.getByText('生成冷链车方案').click();
  await expect(page.getByText('当前可行方案 · ¥ 1080.00')).toBeVisible();
  await page.getByText('查看 3D 装车图').click();
  await page.getByLabel('查看装载对象').selectOption({ index: 1 });
  await page.getByText('查看托内明细').click();
  await page.getByLabel('查看装载对象').selectOption({ index: 1 });
  await expect(page.getByText(/原单第 .*DEMO-01/)).toBeVisible();
  await page.getByRole('button', { name: '查看主数据快照', exact: false }).click();
  await expect(page.getByLabel('物料编码 第1行')).toBeDisabled();
});
