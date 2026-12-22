import { expect, test } from '@playwright/test';

test('从门户进入临床工作台并可返回，商业化入口可独立访问', async ({ page }) => {
  await page.goto('/');
  const clinical = page.getByRole('link', { name: /临床冷链智能装箱/ });
  await expect(page.getByText('商业化物流智能助手')).toBeVisible();
  await expect(page.getByRole('link', { name: /商业化物流智能助手/ })).toBeVisible();
  const lid = clinical.locator('.cooler-lid');
  await clinical.hover();
  await expect(lid).toHaveCSS('opacity', '1');
  await page.getByRole('heading', { name: '智能物流门户' }).hover();
  await expect(lid).toHaveCSS('opacity', '0');
  await clinical.click();
  await expect(page).toHaveURL(/\/data-preparation$/);

  await expect(page.getByRole('heading', { name: '新建发运装箱与比价决策' })).toBeVisible();
  await page.getByRole('link', { name: '返回应用门户' }).click();
  await expect(clinical).toBeVisible();
  await page.getByRole('link', { name: /商业化物流智能助手/ }).click();
  await expect(page).toHaveURL(/\/commercial\/$/);
  await page.reload();
  await expect(page.getByRole('heading', { name: '商业化物流智能助手' })).toBeVisible();
  await page.getByRole('link', { name: '返回应用门户' }).click();
  await expect(clinical).toBeVisible();
});

test('从旧临床书签进入，跨工作台返回后保留原会话', async ({ page }) => {
  await page.goto('/data-preparation');
  await expect(page).toHaveURL(/\/clinical\/data-preparation$/);
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('link', { name: '返回应用门户' }).click();
  await page.getByRole('link', { name: /商业化物流智能助手/ }).click();
  await page.getByRole('link', { name: '返回应用门户' }).click();
  await page.getByRole('link', { name: /临床冷链智能装箱/ }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  const exit = page.getByRole('button', { name: '退出示例' });
  await exit.click();
  await expect(exit).toHaveCount(0);
});
