import { expect, test, type Page } from '@playwright/test';

async function openDraft(
  page: Page,
  change: (i: number) => Record<string, string>,
  length: number,
) {
  const token = (await (await page.request.get('/api/v1/session')).json()).token;
  const headers = { 'X-ALDS-Token': token };
  const sample = await page.request.post('/api/v1/orders/sample', { headers });
  expect(sample.ok()).toBeTruthy();
  const [row] = (await sample.json()).orders;
  const rows = Array.from({ length }, (_, i) => ({
    ...row,
    plan_id: 'PLAN-' + (101 + (i % 40)),
    ...change(i),
  }));
  const saved = await page.request.put('/api/v1/orders', { headers, data: { rows } });
  expect(saved.ok()).toBeTruthy();
  await page.goto('/order-verification');
}

test.afterEach(async ({ page }) => {
  const token = (await (await page.request.get('/api/v1/session')).json()).token;
  await page.request.delete('/api/v1/orders/sample', { headers: { 'X-ALDS-Token': token } });
});

test('问题只列受影响整票，筛选一行后仍对比完整可测清单，换票后需重新确认', async ({ page }) => {
  await openDraft(
    page,
    (i): Record<string, string> => {
      if (i === 2 || i === 42) return { hospital_address: '地址' + i };
      if ([3, 43, 4].includes(i)) return { drug_sap: 'TEMP-' + (i % 40) };
      if (i === 5) return { submitter: '临时查看' };
      return {};
    },
    82,
  );
  const scope = '共 40 票，37 票可测算，3 票暂缓';
  await expect(page.locator('.ticket-breakdown')).toHaveText(scope);
  await page.getByRole('button', { name: '3 票暂缓' }).click();
  await expect(page.locator('.filter-status')).toContainText('6 / 82');
  await page.getByRole('button', { name: '查看问题' }).click();
  const drawer = page.locator('.issue-drawer');
  await expect(drawer.locator('details')).toHaveCount(3);
  await expect(drawer.locator('.issue-target')).toHaveCount(5);
  await drawer.locator('select').selectOption('收货地址冲突');
  await expect(drawer.locator('details')).toHaveCount(1);
  await expect(drawer).toContainText('地址42');
  await drawer.getByRole('button', { name: /第 43 行/ }).click();
  await expect(page.getByLabel('第 43 行医院地址', { exact: true })).toBeFocused();
  await expect(page.locator('.filter-status')).toContainText('6 / 82');
  await page.getByRole('button', { name: '清除筛选' }).click();

  await page
    .locator('.review-grid th')
    .filter({ hasText: '申请人' })
    .first()
    .locator('.ant-table-filter-trigger')
    .click();
  await page
    .locator('.ant-table-filter-dropdown:visible')
    .getByText('临时查看', { exact: true })
    .click();
  await page.getByText('当次发运订单明细').click();
  await expect(page.locator('.filter-status')).toContainText('1 / 82');
  let started = false;
  page.on('request', (r) => {
    if (r.method() === 'POST' && /\/(simulations|calculation-jobs)$/.test(r.url())) started = true;
  });
  await page.route('**/api/v1/datasets/review', async (route) => {
    const response = await route.fetch();
    const issues = await response.json();
    await route.fulfill({
      response,
      json: issues.map((issue: { row: number }) =>
        issue.row === 5 ? { ...issue, row: 6 } : issue,
      ),
    });
  });
  await page.getByRole('button', { name: '开始执行测算' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText(scope);
  await expect(dialog).toContainText('本次移除 PLAN-106');
  await expect(dialog).toContainText('本次新增 PLAN-105');
  await expect(dialog.getByRole('button', { name: '继续测算 37 票' })).toBeEnabled();
  await dialog.getByRole('button', { name: '返回处理' }).click();
  await expect(dialog).toHaveCount(0);
  expect(started).toBe(false);
});

test('从第二个缺尺寸问题开始，按下一项顺序补录后自动复核并保留所有商品行', async ({ page }) => {
  await openDraft(page, (i) => ({ drug_sap: 'TEMP-' + i }), 3);
  await expect(page.getByRole('button', { name: '暂无可测算订单' })).toBeDisabled();
  await page.getByRole('button', { name: '查看问题' }).click();
  await page.locator('.issue-drawer').getByRole('button', { name: '补录尺寸' }).nth(1).click();
  const dialog = page.locator('.size-correction');
  for (const index of [1, 2, 0]) {
    await expect(dialog).toContainText('TEMP-' + index);
    await expect(dialog).toContainText('订单行 ' + (index + 1));
    await dialog.getByLabel('包装长（mm）').fill('100');
    await dialog.getByLabel('包装宽（mm）').fill('25');
    await dialog.getByLabel('包装高（mm）').fill('19');
    await dialog
      .getByRole('button', { name: index === 0 ? '保存临时尺寸' : '保存并补录下一项' })
      .click();
  }
  await expect(dialog).toHaveCount(0);
  await expect(page.locator('.ticket-breakdown')).toHaveText('共 3 票，3 票可测算');
  await expect(page.getByRole('button', { name: '开始执行测算' })).toBeEnabled();
  await expect(page.locator('.review-input.plan_id')).toHaveCount(3);
});

test('换仓后保存仍保留非法输入，重开按当前配置复核，修正前不允许测算', async ({ page }) => {
  await openDraft(page, () => ({ qty: '2' }), 2);
  await expect(page.locator('.ticket-breakdown')).toHaveText('共 2 票，2 票可测算');
  const qty = page.getByLabel('第 1 行数量', { exact: true });
  await qty.fill('12.5');
  await expect(qty).toBeFocused();
  await qty.press('Enter');
  await expect(page.getByLabel('第 2 行数量', { exact: true })).toBeFocused();
  await page.getByRole('button', { name: '修改始发地/供应商' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('始发仓').selectOption('广州');
  const suppliers = dialog.getByRole('checkbox');
  await suppliers.first().uncheck();
  await dialog.getByRole('button', { name: '应用并重新核对' }).click();
  await expect(qty).toHaveValue('12.5');
  await expect(
    page.locator('.portal-footer').getByRole('button', { name: '定位错误' }),
  ).toBeEnabled();
  const save = page.waitForResponse(
    (r) => r.request().method() === 'PUT' && r.url().endsWith('/api/v1/orders'),
  );
  await page.keyboard.press('Control+s');
  const saved = await (await save).json();
  expect(saved.origin).toBe('广州');
  expect(saved.suppliers.length).toBeGreaterThan(0);
  expect(saved.rows[0].qty).toBe('12.5');
  await expect(page.getByRole('button', { name: '保存订单', exact: true })).toBeEnabled();
  await page.reload();
  await expect(qty).toHaveValue('12.5');
  await expect(page.getByText(/始发地：广州市/)).toBeVisible();
  await page.locator('.portal-footer').getByRole('button', { name: '定位错误' }).click();
  await expect(qty).toBeFocused();
  await qty.fill('3');
  await expect(qty).toBeFocused();
  await qty.press('Control+z');
  await expect(qty).toHaveValue('12.5');
  await qty.fill('18');
  await qty.press('Escape');
  await expect(qty).toHaveValue('12.5');
  await expect(page.getByRole('button', { name: '保存订单', exact: true })).toBeEnabled();
  await expect(page).toHaveURL(/order-verification/);
});

for (const grouped of [false, true]) {
  test(
    (grouped ? '暂缓分类及列筛选' : '列筛选') +
      '并排序后从缺尺寸问题进入维护，跨页签保存返回后复核并聚焦原行',
    async ({ page }) => {
      const sap = 'REVIEW-SAP-123';
      await openDraft(
        page,
        (i) => ({
          submitter: i % 2 === 0 ? '回访' : '其他',
          qty: String(i + 1),
          ...(i === 0 ? { drug_sap: sap } : {}),
        }),
        40,
      );
      await expect(page.locator('.ticket-breakdown')).toHaveText('共 40 票，39 票可测算，1 票暂缓');
      const header = (text: string) =>
        page.locator('.review-grid th').filter({ hasText: text }).first();
      await header('申请人').locator('.ant-table-filter-trigger').click();
      await page
        .locator('.ant-table-filter-dropdown:visible')
        .getByText('回访', { exact: true })
        .click();
      await page.getByText('当次发运订单明细').click();
      await expect(page.locator('.filter-status')).toContainText('20 / 40');
      await header('数量').click();
      await header('数量').click();
      await expect(header('数量')).toHaveAttribute('aria-sort', 'descending');
      if (grouped) {
        await page.getByRole('button', { name: '1 票暂缓' }).click();
        await expect(page.locator('.filter-status')).toContainText('1 / 40');
      }
      await page.getByRole('button', { name: '查看问题' }).click();
      await page
        .locator('.issue-drawer')
        .getByRole('link', { name: /维护产品包装尺寸/ })
        .click();
      await expect(page).toHaveURL(/master-data#pv/);
      await page.getByRole('link', { name: /箱型规格/ }).click();
      await page.getByRole('link', { name: /产品包装尺寸/ }).click();
      await page.getByText('新增一行').click();
      const row = page.locator('.mc-table.pv tbody tr').first();
      for (const [label, v] of [
        ['物料编码', sap],
        ['药品/物料名称', '回访物料'],
        ['长（mm）', '110'],
        ['宽（mm）', '50'],
        ['高（mm）', '20'],
      ])
        await row.getByLabel(label + ' 第1行').fill(v);
      await row.getByLabel('默认存储温区 第1行').selectOption('2-8℃');
      await page.getByRole('button', { name: /保存全部更改/ }).click();
      await expect(page.getByText(/主数据已保存/)).toBeVisible();
      await page.getByRole('link', { name: '返回来源页' }).click();
      await expect(page).toHaveURL(/order-verification/);
      await expect(page.locator('.ticket-breakdown')).toHaveText('共 40 票，40 票可测算');
      await expect(page.locator('.filter-status')).toContainText('20 / 40');
      await expect(header('数量')).toHaveAttribute('aria-sort', 'descending');
      const target = page.getByLabel('第 1 行SAP 编码', { exact: true });
      await expect(target).toHaveValue(sap);
      await expect(target).toBeFocused();
      await expect(target).toBeInViewport({ ratio: 1 });
      await expect(page.locator('.review-grid .review-input.qty').last()).toHaveValue('1');
      await expect(page.locator('.review-grid .review-input.qty').nth(-2)).toHaveValue('3');
      await expect(page.getByRole('button', { name: '查看问题' })).toHaveCount(0);
    },
  );
}
