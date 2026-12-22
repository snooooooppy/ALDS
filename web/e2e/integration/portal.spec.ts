import { expect, test } from '@playwright/test';

test('商业化服务不可用时仍可进入临床工作台并返回门户', async ({ page }) => {
  await page.goto('/');
  const clinical = page.getByRole('link', { name: /临床冷链智能装箱/ });
  await expect(page.getByText('商业化物流智能助手')).toBeVisible();
  await expect(page.getByText('服务暂不可用')).toBeVisible();
  await expect(page.getByRole('link', { name: /商业化物流智能助手/ })).toHaveCount(0);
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
});

test('商业化服务就绪后自动启用入口，可在原标签页进入并返回门户', async ({ page }) => {
  let ready = false;
  await page.route('**/commercial/', (route) => {
    if (route.request().method() === 'HEAD') {
      // 旧服务可能回退到首页 HTML，200 不代表商业化服务已就绪。
      return route.fulfill({ status: ready ? 204 : 200 });
    }
    return route.fulfill({
      contentType: 'text/html; charset=utf-8',
      body: '<h1>物流运输优化系统</h1>',
    });
  });
  await page.goto('/');
  const commercial = page.getByRole('link', { name: /商业化物流智能助手/ });
  await expect(page.getByText('服务暂不可用')).toBeVisible();
  await expect(commercial).toHaveCount(0);

  ready = true;
  await expect(commercial).toHaveAttribute('href', '/commercial/');
  await expect(commercial.getByText('进入工作台')).toBeVisible();
  await commercial.press('Enter');
  await expect(page.getByRole('heading', { name: '物流运输优化系统' })).toBeVisible();
  await page.goBack();
  await expect(commercial).toBeVisible();
});

test('从旧临床书签进入，跨工作台返回后保留原会话', async ({ page }) => {
  await page.route('**/commercial/', (route) =>
    route.request().method() === 'HEAD'
      ? route.fulfill({ status: 204 })
      : route.fulfill({ contentType: 'text/html', body: '<h1>Streamlit</h1>' }),
  );
  await page.goto('/data-preparation');
  await expect(page).toHaveURL(/\/clinical\/data-preparation$/);
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('link', { name: '返回应用门户' }).click();
  await page.getByRole('link', { name: /商业化物流智能助手/ }).click();
  await expect(page.getByRole('heading', { name: 'Streamlit' })).toBeVisible();
  await page.goBack();
  await page.getByRole('link', { name: /临床冷链智能装箱/ }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  const exit = page.getByRole('button', { name: '退出示例' });
  await exit.click();
  await expect(exit).toHaveCount(0);
});
