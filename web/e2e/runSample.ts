import { expect, type Page } from '@playwright/test';

export async function runSample(page: Page) {
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await expect(page.locator('#order-block-0')).toBeVisible({ timeout: 20_000 });
}

export async function sampleResults(page: Page) {
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await runSample(page);
  return page.locator('#order-block-0');
}
