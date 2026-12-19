import { expect, type Page } from '@playwright/test';

export async function runSample(page: Page) {
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await expect(page.locator('#order-block-0')).toBeVisible({ timeout: 20_000 });
}
