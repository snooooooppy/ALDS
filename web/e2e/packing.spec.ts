import { expect, test } from '@playwright/test';
test('loads a verified layout, animates it and switches supplier', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('示例数据').first()).toBeVisible();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('button', { name: /下一步.*参数设置/ }).click();
  await page.getByRole('button', { name: '退出示例' }).click();
  await expect(page.getByText('已选 0/0 家')).toBeVisible();
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已选 3/3 家', { exact: false })).toBeVisible();
  await page.selectOption('#mode', 'enforce_3d');
  await page.getByRole('button', { name: '运行分配模拟' }).click();
  // Simulate a new build removing all previously referenced assets.
  await page.route('**/assets/*', (route) => route.fulfill({ status: 404 }));
  await page.getByRole('button', { name: '3D 预览' }).first().click({ timeout: 20000 });
  const dialog = page.getByRole('dialog', { name: '3D 装箱预览' });
  await expect(dialog.locator('canvas,.pv-flat svg')).toBeVisible();
  await expect(dialog.getByText('货物碰撞')).toBeVisible();
  await dialog.getByRole('button', { name: '空箱' }).click();
  await expect(dialog.getByLabel('装箱步骤')).toHaveValue('0');
  await dialog.getByRole('button', { name: '播放', exact: true }).click();
  await expect(dialog.getByLabel('装箱步骤')).not.toHaveValue('0');
  await dialog.getByRole('button', { name: '最终布局', exact: true }).click();
  await dialog.getByRole('button', { name: '俯视' }).click();
  await dialog.locator('.pv-plan').nth(1).click();
  await expect(dialog.locator('main')).toHaveAttribute('aria-busy', 'false');
  await dialog.getByRole('button', { name: '关闭' }).click();
  await page
    .locator('.obhead')
    .filter({ hasText: '订单 P135' })
    .getByRole('button', { name: '3D 预览' })
    .click();
  const balanced = dialog.getByRole('button', { name: '居中均衡' });
  await expect(balanced).toHaveAttribute('aria-pressed', 'true');
  await expect(dialog.getByText('6 / 8 件')).toBeVisible();
  await expect(dialog.getByText('130 mm', { exact: true })).toBeVisible();
  await expect(dialog.getByText('0.0 mm', { exact: true })).toBeVisible();
  await dialog.getByRole('button', { name: '原始布局' }).click();
  await expect(dialog.getByRole('button', { name: '原始布局' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  const floor = dialog.getByRole('button', { name: '优先铺底' });
  await floor.click();
  await expect(floor).toHaveAttribute('aria-pressed', 'true');
  await expect(dialog.getByText('6 / 8 件')).toBeVisible();
  await dialog.getByRole('button', { name: '空箱' }).click();
  await balanced.click();
  await expect(dialog.getByLabel('装箱步骤')).toHaveValue('8');
  await dialog.getByRole('button', { name: '关闭' }).click();
  // Exercise both identical layouts and responses containing only original placements.
  for (const missing of [false, true]) {
    const pattern = '**/plans/*/bins/*';
    await page.route(pattern, async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      if (missing) delete json.layouts;
      else json.layouts = {};
      await route.fulfill({ response, json });
    });
    await page
      .locator('.obhead')
      .filter({ hasText: '订单 P135' })
      .getByRole('button', { name: '3D 预览' })
      .click();
    await expect(floor).toBeEnabled();
    await expect(balanced).toBeEnabled();
    await floor.click();
    await expect(floor).toHaveAttribute('aria-pressed', 'true');
    await balanced.click();
    await expect(balanced).toHaveAttribute('aria-pressed', 'true');
    if (missing) {
      await expect(dialog.getByText('6 / 8 件')).toBeVisible();
      await expect(dialog.getByText('0.0 mm', { exact: true })).toBeVisible();
      await floor.click();
      await expect(dialog.getByText('0.0 mm', { exact: true })).toHaveCount(0);
      await dialog.getByRole('button', { name: '原始布局' }).click();
      await expect(dialog.getByText('3 / 8 件')).toBeVisible();
    } else {
      await expect(dialog.getByRole('status')).toContainText('当前摆放与原始布局相同');
    }
    await dialog.getByRole('button', { name: '关闭' }).click();
    await page.unroute(pattern);
  }
  expect(errors).toEqual([]);
});
