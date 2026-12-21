import { expect, test } from '@playwright/test';

test('外箱示例可筛选、试改和下载，临床会话及列偏好不变', async ({ page }) => {
  await page.goto('/');
  await page.evaluate(() => {
    sessionStorage.setItem(
      'alds-workbench',
      JSON.stringify({ state: { origin: '苏州', suppliers: [], simulationId: null }, version: 0 }),
    );
    localStorage.setItem('alds-show-all', '1');
  });
  await page.goto('/clinical/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await expect(page.getByRole('button', { name: /开始执行测算/ })).toBeVisible();
  const clinicalState = () =>
    page.evaluate(() => [
      sessionStorage.getItem('alds:clinical:workbench'),
      localStorage.getItem('alds:clinical:show-all'),
    ]);
  const before = await clinicalState();
  expect(before[0]).toBeTruthy();
  expect(before[1]).toBe('1');
  await page.goto('/commercial/');
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: '下载示例 Excel' }).click();
  const file = await download;
  expect(file.suggestedFilename()).toContain('完整外箱示例.xlsx');
  expect(await file.failure()).toBeNull();
  await page.getByRole('button', { name: '预览外箱示例' }).click();
  const dialog = page.getByRole('dialog', { name: '批量导入预览' });
  await dialog.getByLabel('按完整外箱数排序').click();
  await expect(dialog.getByRole('row').nth(1)).toContainText('DEMO-02');
  await dialog.getByLabel('筛选导入结果').selectOption('pending');
  await expect(dialog.getByRole('row')).toHaveCount(2);
  const field = dialog.getByLabel('DEMO-02 完整外箱数');
  await expect(field).toHaveAttribute('aria-invalid', 'true');
  await field.fill('23');
  await expect(field).toBeFocused();
  await field.blur();
  await expect(dialog.getByText('没有符合条件的记录')).toBeVisible();
  await dialog.getByRole('button', { name: '关闭预览' }).click();
  await page.reload();
  await page.getByRole('button', { name: '预览外箱示例' }).click();
  await expect(dialog.getByLabel('筛选导入结果')).toHaveValue('pending');
  await expect(field).toHaveValue('2.5');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  expect(await clinicalState()).toEqual(before);
  await page.goto('/clinical/data-preparation');
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('button', { name: '退出示例' }).click();
});

test('商业化装车示例可切换视角，按托盘追溯订单、实际尺寸与坐标', async ({ page }) => {
  await page.goto('/commercial/');
  await page.getByText('3D 装车示例').click();
  const dialog = page.getByRole('dialog', { name: '托盘装车示例' });
  await expect(dialog.locator('canvas')).toBeVisible();
  await dialog.getByLabel('选择托盘').selectOption('PL-01');
  const details = dialog.getByRole('status');
  await expect(details).toContainText('订单 A01 · PL-01 · 320 kg');
  await expect(details).toContainText('1450 mm');
  await expect(details).toContainText(', 0) mm');
  await dialog.getByText('俯视').click();
  await expect(dialog.getByText('俯视')).toHaveAttribute('aria-pressed', 'true');
  await expect(details).toContainText('订单 A01');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
});
test('商业化俯视降级保留六个可选择的独立托盘', async ({ page }) => {
  await page.addInitScript(() => {
    HTMLCanvasElement.prototype.getContext = () => null;
  });
  await page.goto('/commercial/');
  await page.getByText('3D 装车示例').click();
  const cargo = page.locator('.pv-flat svg rect:not(:first-child)');
  await expect(cargo).toHaveCount(6);
  await cargo.first().click();
  await expect(page.getByLabel('选择托盘')).not.toHaveValue('');
});
