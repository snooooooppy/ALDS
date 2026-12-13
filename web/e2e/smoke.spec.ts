import { expect, test } from '@playwright/test';

test('workbench shell loads the first step', async ({ page }) => {
  await page.goto('/');

  await expect(page.getByRole('heading', { name: '数据准备' })).toBeVisible();
});
