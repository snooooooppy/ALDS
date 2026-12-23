import { expect, test } from '@playwright/test';

test('temporary sizes stay with the batch until a separate master confirmation', async ({
  page,
  request,
}) => {
  const token = (await (await request.get('/api/v1/session')).json()).token;
  const headers = { 'X-ALDS-Token': token };
  try {
    const sample = await request.post('/api/v1/orders/sample', { headers });
    expect(sample.ok()).toBeTruthy();
    const [row] = (await sample.json()).orders;
    const sku = 'TEMP-2C-001';
    const upload = await request.put('/api/v1/orders', {
      headers,
      data: { rows: [{ ...row, drug_sap: sku, drug_name: '临时物料', qty: 1 }] },
    });
    expect(upload.ok()).toBeTruthy();
    await page.goto('/order-verification');
    await page.getByRole('button', { name: '补录尺寸' }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toContainText('1 票 · 1 行');
    await dialog.getByLabel('包装长（mm）').fill('110');
    await dialog.getByLabel('包装宽（mm）').fill('24.75');
    await dialog.getByRole('button', { name: '保存临时尺寸' }).click();
    await expect(dialog.getByRole('alert')).toContainText('请填写');
    await dialog.getByLabel('包装高（mm）').fill('20');
    await dialog.getByRole('button', { name: '保存并测算' }).click();
    await expect(page.locator('#order-block-0')).toBeVisible({ timeout: 15000 });
    await page.getByRole('button', { name: /展开明细/ }).click();
    await expect(page.locator('.temporary-size')).toHaveText('临时尺寸 110 × 24.75 × 20 mm');
    const master = async () => (await (await request.get('/api/v1/master')).json()).data.pv;
    expect(await master()).not.toContainEqual(expect.objectContaining({ sap_code: sku }));
    await page.goto('/order-verification');
    await expect(page.getByText('订单字段与主数据校验通过')).toBeVisible();
    await page.getByRole('button', { name: /临时尺寸 · 已补 1/ }).click();
    await expect(dialog).toContainText('重新测算将重置本批次的人工调整和发运勾选');
    await expect(dialog.getByLabel('包装宽（mm）')).toHaveValue('24.75');
    // Canceling after reapplying the same dimensions must leave the old result accessible.
    await page.route('**/api/v1/datasets/review', (route) =>
      route.fulfill({
        json: [{ row: 1, field: 'hospital_city', master: 'quotes', message: '线路待维护' }],
      }),
    );
    await dialog.getByRole('button', { name: '重新测算' }).click();
    await expect(page.locator('.ant-modal-confirm')).toContainText('继续测算');
    await page
      .locator('.ant-modal-confirm')
      .last()
      .getByRole('button', { name: /取\s*消/ })
      .click();
    await expect(page.getByRole('button', { name: /开始执行测算/ })).toBeEnabled();
    await page.unroute('**/api/v1/datasets/review');
    await page.goto('/simulation-results');
    await expect(page.locator('#order-block-0')).toBeVisible();

    await page.goto('/order-verification');
    await page.getByRole('button', { name: /临时尺寸 · 已补 1/ }).click();
    await dialog.getByRole('button', { name: '写入产品主数据' }).click();
    await expect(dialog.getByLabel('默认存储温区')).toHaveValue('');
    await dialog.getByLabel('默认存储温区').selectOption('15-25℃');
    await dialog.getByRole('button', { name: '确认写入产品主数据' }).click();
    await expect(dialog).not.toBeVisible();
    expect(await master()).toContainEqual(
      expect.objectContaining({ sap_code: sku, width_mm: '24.75', temperature: '15-25℃' }),
    );
    await page.goto('/simulation-results');
    await expect(page.getByText('尚未运行模拟。')).toBeVisible();
    await page.goto('/master-data#pv');
    await page.getByRole('button', { name: '操作日志' }).click();
    const event = page.getByRole('dialog', { name: '操作日志' }).locator('tbody tr').first();
    await expect(event).toContainText('订单尺寸补录');
    await expect(event).toContainText(sku);
  } finally {
    await request.delete('/api/v1/orders/sample', { headers });
  }
});

test('publishing the first product enables review and simulation without reloading', async ({
  page,
  request,
}) => {
  const token = (await (await request.get('/api/v1/session')).json()).token;
  const headers = { 'X-ALDS-Token': token };
  try {
    const sample = await request.post('/api/v1/orders/sample', { headers });
    expect(sample.ok()).toBeTruthy();
    const [row] = (await sample.json()).orders;
    const sku = 'TEMP-FIRST';
    const upload = await request.put('/api/v1/orders', {
      headers,
      data: { rows: [{ ...row, drug_sap: sku, qty: 1 }] },
    });
    expect(upload.ok()).toBeTruthy();
    expect((await request.delete('/api/v1/datasets/pv', { headers })).ok()).toBeTruthy();
    await page.goto('/order-verification');
    const run = page.getByRole('button', { name: /开始执行测算/ });
    await expect(run).toBeDisabled();
    await page.getByRole('button', { name: '补录尺寸' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('包装长（mm）').fill('110');
    await dialog.getByLabel('包装宽（mm）').fill('25');
    await dialog.getByLabel('包装高（mm）').fill('20');
    await dialog.getByRole('button', { name: '保存临时尺寸' }).click();
    await page.getByRole('button', { name: /临时尺寸 · 已补 1/ }).click();
    await expect(run).toBeDisabled();
    await dialog.getByRole('button', { name: '写入产品主数据' }).click();
    await dialog.getByLabel('默认存储温区').selectOption('15-25℃');
    await dialog.getByRole('button', { name: '确认写入产品主数据' }).click();
    await expect(dialog).not.toBeVisible();
    await expect(run).toBeEnabled();
    await expect(page.getByText('订单字段与主数据校验通过')).toBeVisible();
    await run.click();
    await expect(page.locator('#order-block-0')).toBeVisible({ timeout: 15000 });
  } finally {
    await request.delete('/api/v1/orders/sample', { headers });
  }
});
