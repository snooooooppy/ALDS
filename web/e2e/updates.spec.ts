import { expect, test } from '@playwright/test';

test('更新日志可筛选、关闭，保留当前工作台页面', async ({ page }) => {
  await page.goto('/data-preparation');
  const url = page.url();
  const trigger = page.getByRole('button', { name: '更新日志', exact: true });
  const dialog = page.getByRole('dialog', { name: '更新日志' });
  await trigger.click();
  await expect(dialog.getByRole('heading', { name: '按整票运输成本推荐装箱方案' })).toBeVisible();
  await expect(dialog.getByRole('heading', { name: '冷链订单箱型推荐' })).toBeAttached();
  await dialog.getByRole('button', { name: '新增' }).click();
  await expect(dialog.getByText(/还有多少票订单可能降低运费/)).toBeVisible();
  await dialog.getByRole('button', { name: '优化' }).click();
  await expect(dialog.getByText(/线路合同价/)).toBeVisible();
  await expect(dialog.getByText(/不同箱型组合的总运费/)).toBeVisible();
  await dialog.getByRole('button', { name: '修复' }).click();
  await expect(dialog.getByText(/不同规格商品混装时容易选用大箱/)).toBeVisible();
  await expect(dialog.getByText(/不同箱型组合的总运费/)).toHaveCount(0);
  await expect(dialog.getByText(/原始尺寸与摆放尺寸/)).toBeVisible();
  await expect(dialog.getByText(/按箱号查看商品清单/)).toHaveCount(0);
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(trigger).toBeFocused();
  await expect(page).toHaveURL(url);
  await page.setViewportSize({ width: 375, height: 700 });
  await trigger.click();
  await expect(dialog.getByRole('button', { name: '全部' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await expect(dialog.getByText(/按箱号查看商品清单/)).toBeVisible();
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBeTruthy();
  await dialog.getByRole('button', { name: '关闭更新日志' }).click();
  await expect(dialog).toBeHidden();
});
