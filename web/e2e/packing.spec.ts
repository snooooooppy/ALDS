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
  await expect(page.locator('.parameter-fields')).toContainText('三维强校验');
  await expect(page.locator('.parameter-fields')).toContainText('箱数优先');
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await expect(page.locator('#order-block-0')).toBeVisible({ timeout: 20000 });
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
  await page.getByLabel('搜索测算结果').fill('P135');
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

  await page.getByLabel('搜索测算结果').fill('P134');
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
  const inputs = dialog.locator('.review-input[data-index="0"]');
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
  await page.locator('details.adv > summary').click();
  await page.getByText('添加产品规则').click();
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await expect(page.getByText('请选择药品', { exact: true })).toBeVisible();
  await page.getByText('恢复默认规则').click();
  await expect(page.getByText('移除产品规则')).toHaveCount(0);
  await page.locator('#mode').click();
  await page.locator('.ant-select-item-option').filter({ hasText: '标量模式' }).click();
  await page.locator('#strategy').click();
  await page.locator('.ant-select-item-option').filter({ hasText: '综合最优' }).click();
  await expect(page.getByText(/整票分数越低越优/)).toBeVisible();
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await expect(page.locator('header p').filter({ hasText: '综合最优' })).toBeVisible();
  const block = page.locator('#order-block-0');
  const supplier = block.locator('select').first();
  await expect(supplier).toHaveValue('中集冷云');
  await expect(page.getByRole('button', { name: '批量调整' })).toHaveCount(0);
  await block.getByRole('button', { name: /展开明细/ }).click();
  const count = block.getByLabel('箱数').first();
  await count.fill('2');
  const results = page.locator('.decision-scroll');
  await results.evaluate((el) => (el.scrollTop = el.scrollHeight));
  await expect(page.locator('#order-block-49')).toBeInViewport();
  await expect(count).toBeFocused();
  await results.evaluate((el) => (el.scrollTop = 0));
  await expect(count).toHaveValue('2');
  await count.press('Enter');
  await expect(block.getByText('已修改未保存')).toBeVisible();
  await page.reload();
  await block.getByRole('button', { name: /展开明细/ }).click();
  await expect(count).toHaveValue('2');
  await block.getByRole('button', { name: '撤销本票修改' }).click();
  await expect(count).toHaveValue('1');
  await supplier.selectOption('华冷医药物流');
  await expect(block.getByText('已保存', { exact: true })).toBeVisible();
  await page.reload();
  await expect(supplier).toHaveValue('华冷医药物流');
  await expect(block.getByText('已保存', { exact: true })).toBeVisible();
});

test('edits zones and shared sizes in a single isolated draft and guards references', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('link', { name: '主数据维护' }).click();
  await page.getByRole('link', { name: /运输温区/ }).click();
  const save = page.getByRole('button', { name: /保存全部更改/ });
  await expect(save).toBeDisabled();
  await page.getByText('新增一行').click();
  const row = page.locator('tbody tr').first();
  for (const [i, v] of ['5-15℃', '控温', '5', '15', '不可混装'].entries())
    await row.locator('input').nth(i).fill(v);
  await expect(row).toHaveClass(/\bchanged\b/);
  page.once('dialog', (d) => d.dismiss());
  const geo = page.getByRole('link', { name: /箱型规格/ });
  await geo.click();
  await expect(page.getByLabel('温区标签 第1行')).toHaveValue('5-15℃');
  page.once('dialog', (d) => d.accept());
  await geo.click();
  await page.getByText('新增一行').click();
  for (const cell of await row.locator('input').all()) await cell.fill('200');
  await row.locator('select').selectOption('5-15℃');
  await expect(row.locator('output')).toHaveText('8');
  await expect(save).toContainText('2');
  await save.click();
  await expect(save).toBeDisabled();
  await page.reload();
  await expect(row.locator('select')).toHaveValue('5-15℃');
  await page.getByRole('link', { name: /供应商报价/ }).click();
  await page.getByText('新增一行').click();
  for (const [i, v] of ['测试物流', '苏州', '广州', '86.50'].entries())
    await row.locator('input').nth(i).fill(v);
  await row.locator('select').first().selectOption('5-15℃');
  await row.locator('select').last().selectOption({ label: '200 × 200 × 200 mm' });
  await save.click();
  await expect(save).toBeDisabled();
  await geo.click();
  const message = page.waitForEvent('dialog');
  const click = row.getByRole('button').click();
  const dialog = await message;
  expect(dialog.message()).toContain('被供应商报价引用');
  await dialog.accept();
  await click;
});

test('corrects invalid spreadsheet cells before appending products', async ({ page }) => {
  await page.goto('/master-data#pv');
  await page.locator('input[type=file]').setInputFiles({
    name: '产品.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(
      '物料编码,药品/物料名称,默认存储温区,长（mm）,宽（mm）,高（mm）\nTEST-210,试剂,2-8℃,abc,50,10',
    ),
  });
  const drawer = page.getByRole('dialog');
  const apply = drawer.getByRole('button', { name: /导入 1 条/ });
  await expect(apply).toBeDisabled();
  await drawer.getByLabel('长（mm） 第1行').fill('100');
  await apply.click();
  await expect(drawer).toBeHidden();
  await page.getByRole('button', { name: /保存全部更改/ }).click();
  await expect(page.getByText(/主数据已保存/)).toBeVisible();
  await page.reload();
  await page.getByRole('searchbox').fill('TEST-210');
  await expect(page.locator('tbody output')).toHaveText('0.05');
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
  const author = page.getByLabel('第 1 行申请人', { exact: true });
  const last = page.getByLabel('第 1 行父记录', { exact: true });
  const scroll = async (delta: number) => {
    await page.getByRole('grid').hover();
    await page.mouse.wheel(delta, 0);
  };
  await expect(page.getByRole('grid')).toHaveAttribute('aria-colcount', '36');
  await author.fill('核对测试');
  await scroll(6000);
  await last.fill('00100');
  await scroll(-6000);
  await page.getByLabel('第 1 行数量', { exact: true }).fill('0');
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await expect(page.locator('.portal-footer').getByRole('alert')).toContainText('正整数');
  await expect(page.getByLabel('第 1 行数量', { exact: true })).toBeFocused();
  await page.getByLabel('第 1 行数量', { exact: true }).fill('10');
  await page.getByText('← 修改始发地/供应商').click();
  await page.getByRole('link', { name: /订单明细核对/ }).click();
  await expect(author).toHaveValue('核对测试');
  await scroll(6000);
  await expect(last).toHaveValue('00100');
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await page.getByLabel(/^发运 P101/).uncheck();
  await expect(page.locator('.metrics')).toContainText('已勾选 49 / 50');
  const viewport = page.locator('.decision-scroll');
  await viewport.evaluate((el) => (el.scrollTop = el.scrollHeight));
  await expect(page.locator('#order-block-49')).toBeVisible();
  await expect(page.locator('#order-block-0')).toHaveCount(0);
  await viewport.evaluate((el) => (el.scrollTop = 0));
  await expect(page.getByLabel(/^发运 P101/)).not.toBeChecked();
  await page.getByRole('button', { name: '费用分析' }).click();
  const chart = page.getByRole('dialog');
  await expect(chart).toContainText('已选 49 票');
  await expect(chart.locator('[role=img] svg').first()).toBeVisible();
  await chart.getByText('承运票数', { exact: true }).click();
  await expect(chart.getByRole('img', { name: /承运票数/ })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(chart).toBeHidden();
  const review = page.getByRole('button', { name: '复核发运方案 →' });
  await review.click();
  await page.getByRole('button', { name: '返回修改', exact: true }).click();
  await expect(page.getByLabel(/^发运 P101/)).toBeEnabled();
  await review.click();
  await page.getByRole('button', { name: '锁定 49 票并生成报表' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('49 票');
  for (const name of ['下载模拟结果 Excel', '下载预约单 Excel']) {
    const download = page.waitForEvent('download');
    await dialog.getByText(name).click();
    expect((await download).suggestedFilename()).toMatch(/^示例-/);
    expect(await (await download).failure()).toBeNull();
  }
  await page.keyboard.press('Escape');
  await page.reload();
  await expect(page.locator('.metrics')).toContainText('已勾选 49 / 50');
  await expect(page.getByLabel(/^发运 P101/)).toBeDisabled();
  await page.locator('.dispatch-brand').click();
  await expect(page.locator('.dispatch-batch')).toContainText('49 票');
});

test('pastes a rectangle across virtual rows and rejects overflow atomically', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await expect(page.getByText(/订单匹配检查|产品、温区及线路匹配通过/)).toHaveCount(0);
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  const author = page.getByLabel('第 1 行申请人', { exact: true });
  const paste = async (text: string) =>
    author.evaluate((el, value) => {
      const clipboardData = new DataTransfer();
      clipboardData.setData('text/plain', value);
      el.dispatchEvent(
        new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }),
      );
    }, text);
  await author.focus();
  expect(await page.locator('.review-input').count()).toBeLessThan(64 * 8);
  await paste(Array.from({ length: 65 }, () => '溢出').join('\n'));
  await expect(page.getByText(/粘贴范围超过/)).toBeVisible();
  await expect(author).not.toHaveValue('溢出');
  const original = await author.inputValue();
  await paste('甲\t0001\n乙\t0002');
  await page.getByRole('button', { name: '撤销粘贴' }).click();
  await expect(author).toHaveValue(original);
  await expect(page.getByLabel('第 2 行方案编号', { exact: true })).toHaveValue('P102');
  await paste(Array.from({ length: 64 }, (_, i) => '申请' + i + '\t00' + i).join('\r\n') + '\r\n');
  await expect(author).toHaveValue('申请0');
  await author.press('Enter');
  await expect(page.getByLabel('第 2 行申请人', { exact: true })).toBeFocused();
  await paste(
    Array.from({ length: 60 }, (_, i) => (i === 59 ? '待验证\t' : '申请' + i + '\t00' + i)).join(
      '\n',
    ),
  );
  await page.getByRole('button', { name: /保存订单/ }).click();
  const invalid = page.getByLabel('第 60 行方案编号', { exact: true });
  await expect(invalid).toBeFocused();
  await invalid.fill('0059');
  await page.getByRole('button', { name: /保存订单/ }).click();
  await expect(page.getByText('订单已保存', { exact: true })).toBeVisible();
  const saved = await (await page.request.get('/api/v1/orders')).json();
  expect(saved.rows[63]).toMatchObject({ submitter: '申请63', plan_id: '0063' });
});
