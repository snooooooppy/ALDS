import { expect, test } from '@playwright/test';
test('loads a verified layout, animates it and switches supplier', async ({ page }) => {
  const originalSuppliers: string[] = await (
    await page.request.get('/api/v1/datasets/suppliers')
  ).json();
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('示例数据').first()).toBeVisible();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('button', { name: '退出示例' }).click();
  await expect(page.getByRole('button', { name: '退出示例' })).toHaveCount(0);
  await expect(page.getByText(`已选 ${originalSuppliers.length} 家`)).toBeVisible();
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await page.locator('.advanced > summary').click();
  await expect(page.locator('#mode')).toHaveValue('enforce_3d');
  await expect(page.locator('#strategy')).toHaveValue('boxes');
  await page.getByRole('button', { name: /开始执行测算/ }).click();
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
    .locator('.result-table tbody')
    .filter({ hasText: 'P135' })
    .getByRole('button', { name: '3D 预览' })
    .click();
  const modes = dialog.getByRole('group', { name: '摆放方式' });
  const toggle = modes.getByRole('button');
  await expect(toggle).toHaveCount(1);
  await expect(toggle).toHaveAccessibleName('摆放方式 1');
  await expect(dialog.getByText('8 / 8 件').first()).toBeVisible();
  await toggle.click();
  await expect(toggle).toHaveAccessibleName('摆放方式 2');
  await expect(dialog.getByText('130 mm', { exact: true })).toBeVisible();
  await dialog.getByLabel('播放方式').selectOption('layers');
  const steps = dialog.getByLabel('装箱步骤');
  await expect(steps).toHaveAttribute('max', '2');
  await dialog.getByRole('button', { name: '下一步' }).click();
  await expect(steps).toHaveValue('1');
  await dialog.getByRole('button', { name: '播放', exact: true }).click();
  await expect(steps).toHaveValue('2');
  await dialog.getByLabel('分层', { exact: true }).selectOption('65');
  await expect(dialog.getByLabel('分层', { exact: true })).toHaveValue('65');
  await dialog.getByLabel('播放方式').selectOption('items');
  await toggle.click();
  await expect(steps).toHaveValue('8');
  await expect(dialog.getByText(/智能推荐|居中均衡|分层整齐|紧凑低堆|原始布局/)).toHaveCount(0);
  await dialog.getByRole('button', { name: '关闭' }).click();

  // P134 splits into two temperatures. Both cartons stay in the same scene.
  await page
    .locator('.result-table tbody')
    .filter({ hasText: 'P134' })
    .getByRole('button', { name: '3D 预览' })
    .click();
  await dialog.getByRole('button', { name: /箱组 2/ }).click();
  await expect(dialog.locator('.pv-hud')).toBeVisible();
  await dialog.getByRole('button', { name: '全部箱组' }).click();
  const boxes = dialog.locator('.pv-label, .pv-flat g');
  await expect(boxes).toHaveCount(2);
  await expect(dialog.locator('canvas,.pv-flat svg')).toHaveCount(1);
  await expect(steps).toHaveAttribute('max', '5');
  await dialog.getByRole('button', { name: /第 2 箱/ }).click();
  await expect(dialog.locator('.pv-detail-title')).toContainText('第 2 箱');
  await expect(boxes).toHaveCount(2);
  await toggle.click();
  await expect(toggle).toHaveAccessibleName('摆放方式 2');
  await expect(boxes).toHaveCount(2);
  await dialog.getByRole('button', { name: '空箱' }).click();
  await expect(dialog.locator('.pv-detail-title')).toContainText('第 1 箱');
  await dialog.getByRole('button', { name: '最终布局' }).click();
  await expect(dialog.locator('.pv-detail-title')).toContainText('第 2 箱');
  await expect(steps).toHaveValue('5');
  await dialog.getByRole('button', { name: '关闭' }).click();
  expect(errors).toEqual([]);
});

test('preserves fields across column changes and saves the exact draft after reload', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  const dialog = page.locator('.portal-page');
  const inputs = dialog.locator('tbody tr').first().locator('input');
  await inputs.nth(0).fill('test author');
  await expect(inputs.nth(1)).toHaveValue('P101');
  await dialog.getByRole('button', { name: '列设置' }).click();
  const columns = page.getByRole('dialog', { name: /列显隐/ });
  await columns.getByRole('checkbox', { name: '提交人' }).uncheck();
  await columns.getByRole('button', { name: '应用并记住' }).click();
  await expect(inputs.first()).toHaveValue('P101');
  await dialog.getByRole('button', { name: '保存订单' }).click();
  await expect(page.getByText('订单已保存', { exact: true })).toBeVisible();
  const rows = await (await page.request.get('/api/v1/orders')).json();
  expect(rows.rows[0]).toMatchObject({ plan_id: 'P101', submitter: 'test author' });
  await page.locator('.advanced > summary').click();
  await page.selectOption('#mode', 'scalar');
  await page.selectOption('#strategy', 'balanced');
  await expect(page.getByText(/整票分数越低越优/)).toBeVisible();
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await expect(page.locator('header p').filter({ hasText: '综合最优' })).toBeVisible();
  const block = page.locator('#order-block-0');
  const supplier = block.locator('select').first();
  await expect(supplier).toHaveValue('中集冷云');
  await page.getByRole('button', { name: '批量调整' }).click();
  await block.getByLabel(/^批量 /).check();
  await page.locator('#batchBar select').first().selectOption('华冷医药物流');
  await page
    .locator('#batchBar')
    .getByRole('button', { name: '应用', exact: true })
    .first()
    .click();
  await expect(block.getByText('已修改未保存')).toBeVisible();
  await page.reload();
  await expect(supplier).toHaveValue('华冷医药物流');
  await expect(block.getByText('已修改未保存')).toBeVisible();
  await block.getByRole('button', { name: '撤销本票修改' }).click();
  await expect(supplier).toHaveValue('中集冷云');
  await page.reload();
  await expect(supplier).toHaveValue('中集冷云');
  await page.getByRole('button', { name: '批量调整' }).click();
  await block.getByLabel(/^批量 /).check();
  await page.locator('#batchBar select').first().selectOption('华冷医药物流');
  await page
    .locator('#batchBar')
    .getByRole('button', { name: '应用', exact: true })
    .first()
    .click();
  await expect(block.getByText('已修改未保存')).toBeVisible();
  await page.getByRole('button', { name: '批量保存', exact: true }).click();
  await expect(block.getByText('已保存', { exact: true })).toBeVisible();
  await page.reload();
  await expect(supplier).toHaveValue('华冷医药物流');
  await expect(block.getByText('已保存', { exact: true })).toBeVisible();
});

test('manages a temperature and a box in the isolated master data page', async ({ page }) => {
  await page.goto('/');
  const loaded = page.waitForResponse('**/orders/sample');
  await page.getByRole('button', { name: '载入示例' }).click();
  expect((await loaded).ok()).toBeTruthy();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('link', { name: '主数据维护' }).click();
  await page.getByLabel('新增温区').fill('5~15℃');
  await page.getByRole('button', { name: '添加温区' }).click();
  const zone = page.getByRole('button', { name: '5-15℃', exact: true });
  await expect(zone).toBeVisible();
  await page.reload();
  await expect(zone).toBeVisible();
  const card = page.locator('.dcard').filter({ hasText: '箱型规格' });
  await card.getByRole('button', { name: '新增记录' }).click();
  const modal = page.getByRole('dialog', { name: '新增箱型规格' });
  await modal.getByLabel('供应商').fill('S-TEST');
  await modal.getByLabel('箱型', { exact: true }).fill('BX-TEST');
  await modal.getByLabel(/计价容积/).fill('25');
  for (const name of ['内长', '内宽', '内高']) await modal.getByLabel(new RegExp(name)).fill('200');
  await modal.getByLabel('适用温区').selectOption('5-15℃');
  await modal.getByRole('button', { name: '保存新增' }).click();
  await expect(modal).toHaveCount(0);
  await zone.click();
  page.on('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: '删除温区' }).click();
  await expect(page.getByText(/正在被箱型规格使用/)).toBeVisible();
  await card.getByRole('button', { name: '在线查看' }).click();
  const row = page.getByRole('row').filter({ hasText: 'BX-TEST' });
  await row.getByRole('button', { name: '删除' }).click();
  await expect(row).toHaveCount(0);
  await page.getByRole('button', { name: '关闭', exact: true }).click();
  await page.getByRole('button', { name: '删除温区' }).click();
  await expect(zone).toHaveCount(0);
});

test('imports handwritten supplier temperatures and refreshes the master list', async ({
  page,
}) => {
  await page.goto('/');
  const loaded = page.waitForResponse('**/orders/sample');
  await page.getByRole('button', { name: '载入示例' }).click();
  expect((await loaded).ok()).toBeTruthy();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('link', { name: '主数据维护' }).click();
  const quotes = page.locator('.dcard').filter({ hasText: '供应商报价' });
  const uploadResponse = page.waitForResponse('**/datasets/quotes/import');
  await quotes.locator('input[type=file]').setInputFiles({
    name: '手填温区.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(
      '供应商,适用温区,计价容积（L）,始发城市,目的城市,单价（元/箱）\n中集冷云,−25至−15°C,0-15,苏州,上海,148.80\n中集冷云,5~15℃,101–130,苏州,上海,390.60',
    ),
  });
  const response = await uploadResponse;
  expect(response.ok(), await response.text()).toBeTruthy();
  await expect(page.getByText(/已新增 1 个温区/)).toBeVisible();
  await expect(page.getByRole('button', { name: '5-15℃', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '-25至-15℃', exact: true })).toHaveCount(1);
  await quotes.getByRole('button', { name: '在线查看' }).click();
  await expect(page.getByRole('cell', { name: '-25至-15℃', exact: true })).toBeVisible();
  await expect(page.getByRole('cell', { name: '101-130', exact: true })).toBeVisible();
});

test('allows all order columns to be edited and locks the selected shipment only', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await page.getByRole('button', { name: '列设置' }).click();
  await page.getByRole('button', { name: '全显' }).click();
  await page.getByRole('button', { name: '应用并记住' }).click();
  const fields = page.locator('.review-table tbody tr').first().locator('input');
  await expect(fields).toHaveCount(35);
  for (const field of await fields.all()) await expect(field).toBeEditable();
  await fields.first().fill('核对测试');
  await fields.last().fill('00100');
  await page.getByLabel('第 1 行数量', { exact: true }).fill('0');
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await expect(page.getByRole('alert')).toContainText('正整数');
  await fields.nth(7).fill('10');
  await page.getByText('← 修改始发地/供应商').click();
  await page.getByRole('link', { name: /订单明细核对/ }).click();
  await expect(fields.first()).toHaveValue('核对测试');
  await expect(fields.last()).toHaveValue('00100');
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await page.getByLabel(/^发运 P101/).uncheck();
  await expect(page.locator('.metrics')).toContainText('已勾选 49 / 50');
  await page.getByRole('button', { name: /确认方案并导出/ }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('49 票');
  for (const name of ['下载模拟结果 Excel', '下载预约单 Excel']) {
    const download = page.waitForEvent('download');
    await dialog.getByText(name).click();
    expect(await (await download).failure()).toBeNull();
  }
  await page.keyboard.press('Escape');
  await page.reload();
  await expect(page.locator('.metrics')).toContainText('已勾选 49 / 50');
  await expect(page.getByLabel(/^发运 P101/)).toBeDisabled();
  await page.locator('.dispatch-brand').click();
  await expect(page.locator('.dispatch-batch')).toContainText('49 票');
});
