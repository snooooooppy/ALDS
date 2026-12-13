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
  await expect(page.locator('#mode')).toHaveValue('enforce_3d');
  await expect(page.locator('#strategy')).toHaveValue('boxes');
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
      await expect(dialog.getByText('6 / 8 件')).toBeVisible();
      await expect(dialog.getByText('130 mm', { exact: true })).toBeVisible();
      await expect(dialog.getByRole('button', { name: '原始布局' })).toHaveAttribute(
        'aria-pressed',
        'true',
      );
    } else {
      await expect(dialog.getByRole('status')).toContainText('当前摆放与原始布局相同');
    }
    await dialog.getByRole('button', { name: '关闭' }).click();
    await page.unroute(pattern);
  }
  expect(errors).toEqual([]);
});

test('preserves fields across column changes and saves the exact draft after reload', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('button', { name: '在线查看 / 编辑' }).click();
  const dialog = page.getByRole('dialog', { name: /待分析订单/ });
  const inputs = dialog.locator('tbody tr').first().locator('input');
  await inputs.nth(0).fill('test author');
  await expect(inputs.nth(1)).toHaveValue('P101');
  await dialog.getByRole('button', { name: '列设置' }).click();
  const columns = page.getByRole('dialog', { name: /列显隐/ });
  await columns.getByRole('checkbox', { name: '提交人' }).uncheck();
  await columns.getByRole('button', { name: '应用并记住' }).click();
  await expect(inputs.first()).toHaveValue('P101');
  await dialog.getByRole('button', { name: '保存订单' }).click();
  await expect(dialog).toHaveCount(0);
  const rows = await (await page.request.get('/api/v1/orders')).json();
  expect(rows.rows[0]).toMatchObject({ plan_id: 'P101', submitter: 'test author' });
  await page.getByRole('button', { name: /下一步.*参数设置/ }).click();
  await expect(page.getByText('已选 3/3 家', { exact: false })).toBeVisible();
  await page.selectOption('#mode', 'scalar');
  await page.selectOption('#strategy', 'balanced');
  await expect(page.getByText(/整票分数越低越优/)).toBeVisible();
  await page.getByRole('button', { name: '运行分配模拟' }).click();
  await expect(page.locator('header .pill').filter({ hasText: '综合最优' })).toBeVisible();
  const block = page.locator('#order-block-0');
  const supplier = block.locator('select').first();
  await expect(supplier).toHaveValue('中集冷云');
  await block.locator('.obhead input').check();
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
  await block.locator('.obhead input').check();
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
