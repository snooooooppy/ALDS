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
  await expect(page.getByText(/高级测算设置|修改参数/)).toHaveCount(0);
  // Force a two-layer layout for P135 through the global product rule.
  await page.locator('.operator summary').click();
  await page.locator('.operator').getByRole('link', { name: '主数据维护' }).click();
  await page.getByRole('link', { name: '高级测算设置' }).click();
  await page.locator('details.adv > summary').click();
  await page.getByText('添加产品规则').click();
  await page.getByRole('combobox', { name: '药品 SAP' }).click();
  await page.locator('.ant-select-item-option').filter({ hasText: 'CN05-IBI363011' }).click();
  for (const name of ['YXZ', 'XZY', 'YZX', 'ZXY', 'ZYX']) {
    await page.getByRole('checkbox', { name, exact: true }).uncheck();
  }
  const save = page.getByRole('button', { name: /保存全部更改/ });
  await save.click();
  await expect(save).toBeDisabled();
  await page.getByRole('link', { name: /订单明细核对/ }).click();
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await expect(page.locator('#order-block-0')).toBeVisible({ timeout: 20000 });
  // Simulate a new build removing all previously referenced assets.
  await page.route('**/assets/*', (route) => route.fulfill({ status: 404 }));
  await page.getByRole('button', { name: '3D 预览' }).first().click({ timeout: 20000 });
  const dialog = page.getByRole('dialog', { name: '3D 装箱预览' });
  await expect(dialog.locator('canvas,.pv-flat svg')).toBeVisible();
  await expect(dialog.locator('.pv-hud')).toContainText('空间利用率');
  await expect(dialog.locator('.pv-hud')).not.toContainText('本箱校验');
  await expect(dialog.locator('.pv-scene .pv-modes')).toBeVisible();
  await expect(dialog.getByText('货物碰撞')).toBeHidden();
  await dialog.getByText('校验明细', { exact: true }).click();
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
  await dialog.getByText('摆放与空间参数', { exact: true }).click();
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
  await page.locator('.operator summary').click();
  await expect(page.getByRole('button', { name: '退出应用' })).toBeVisible();
  await page.locator('.operator').getByRole('link', { name: '主数据维护' }).click();
  await page.getByRole('link', { name: '高级测算设置' }).click();
  await expect(page.locator('.parameter-fields')).toContainText('三维强校验');
  await expect(page.locator('.parameter-fields')).toContainText('箱数优先');
  await page.locator('details.adv > summary').click();
  await page.getByText('添加产品规则').click();
  const saveSettings = page.getByRole('button', { name: /保存全部更改/ });
  await saveSettings.click();
  await expect(page.getByText('请选择药品', { exact: true })).toBeVisible();
  await page.getByText('恢复默认规则').click();
  await expect(page.getByText('移除产品规则')).toHaveCount(0);
  await page.locator('#mode').click();
  await page.locator('.ant-select-item-option').filter({ hasText: '标量模式' }).click();
  await page.locator('#strategy').click();
  await page.locator('.ant-select-item-option').filter({ hasText: '综合最优' }).click();
  await expect(page.getByText(/整票分数越低越优/)).toBeVisible();
  await saveSettings.click();
  await expect(saveSettings).toBeDisabled();
  await page.reload();
  await expect(page.locator('.parameter-fields')).toContainText('综合最优');
  await page.getByRole('link', { name: /订单明细核对/ }).click();
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await expect(page.locator('.run-info').filter({ hasText: '综合最优' })).toBeVisible();
  const block = page.locator('#order-block-0');
  const supplier = block.locator('select').first();
  await expect(supplier).toHaveValue('中集冷云');
  await expect(page.getByRole('button', { name: '批量调整' })).toHaveCount(0);
  await block.getByRole('button', { name: /展开明细/ }).click();
  const count = block.getByLabel('箱数').first();
  const previous = await block.locator('.order-cost b').innerText();
  await count.fill('2');
  await expect(block.getByText('已修改未保存')).toBeVisible();
  await expect(block.locator('.order-cost b')).not.toHaveText(previous);
  await expect(block.locator('.box-detail td.num:last-child b')).toHaveText(
    await block.locator('.order-cost b').innerText(),
  );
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
  await expect(
    page.locator('.dispatch-summary').getByRole('link', { name: '主数据维护' }),
  ).toBeVisible();
  await expect(page.locator('.dispatch-links a')).toHaveCount(3);
  await expect(page.getByText('高级测算设置')).toHaveCount(0);
  await expect(page.locator('.operator summary')).toContainText('测试001');
  await page.locator('.operator summary').click();
  await page.locator('.operator').getByRole('link', { name: '主数据维护' }).click();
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
  await expect
    .poll(async () =>
      page
        .locator('.review-grid')
        .evaluate((el) =>
          Math.abs(
            el.querySelector('.ant-table-thead th:last-child')!.getBoundingClientRect().x -
              (el.querySelector('.ag-cell[col-id=parent_record]')?.getBoundingClientRect().x ??
                -100),
          ),
        ),
    )
    .toBeLessThan(2);
  await expect
    .poll(() =>
      page.locator('.review-grid').evaluate((el) => {
        const headers = el.querySelectorAll('.ant-table-thead th');
        return ['line', 'submitter', 'plan_id'].every(
          (id, i) =>
            Math.abs(
              headers[i].getBoundingClientRect().x -
                el.querySelector('.ag-cell[col-id=' + id + ']')!.getBoundingClientRect().x,
            ) < 2,
        );
      }),
    )
    .toBe(true);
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
  await expect(page.locator('.decision .portal-footer')).toContainText('已勾选 49 / 50');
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
  const review = page.getByRole('button', { name: '确认方案并导出报表' });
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
  await expect(page.locator('.decision .portal-footer')).toContainText('已勾选 49 / 50');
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

test('checks unsaved cells and locates filtered and hidden errors before calculation', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  const ok = page.getByText('订单字段与主数据校验通过');
  await expect(ok).toBeVisible();
  const qty = page.getByLabel('第 1 行数量', { exact: true });
  await qty.fill('0');
  await expect(page.locator('.review-notice')).toContainText('数量必须为正整数');
  await qty.fill('7');
  const sap = page.getByLabel('第 1 行SAP 编码', { exact: true });
  const initial = await sap.inputValue();
  await sap.fill('UNKNOWN-SKU');
  await expect(page.locator('.review-notice')).toContainText('缺少产品尺寸 UNKNOWN-SKU');
  const downloading = page.waitForEvent('download');
  await page.getByRole('button', { name: '下载待维护清单' }).click();
  const checklist = await downloading;
  expect(checklist.suggestedFilename()).toContain('待维护清单.xlsx');
  expect(await checklist.failure()).toBeNull();
  await expect(sap).toHaveAttribute('aria-invalid', 'true');
  const header = page.locator('.ant-table-thead th').filter({ hasText: '方案编号' });
  await header.locator('.ant-table-filter-trigger').click();
  const menu = page.locator('.ant-table-filter-dropdown:visible');
  await menu.getByText('P102', { exact: true }).click();
  await menu.getByRole('button', { name: /确.*定/ }).click();
  await expect(sap).toHaveCount(0);
  await expect(page.getByLabel('第 2 行方案编号', { exact: true })).toHaveValue('P102');
  await page.locator('.issue-target').first().click();
  await expect(sap).toBeFocused();
  await sap.fill(initial);
  await expect(ok).toBeVisible();
  await expect(page.getByRole('button', { name: '下载待维护清单' })).toHaveCount(0);
  await page.getByRole('button', { name: /保存订单/ }).click();
  await expect(page.getByText('订单已保存', { exact: true })).toBeVisible();
  const saved = await (await page.request.get('/api/v1/orders')).json();
  expect(saved.rows).toHaveLength(64);
  expect(saved.rows[0].qty).toBe(7);
  expect(saved.rows[0].drug_sap).toBe(initial);
});

test('flags a missing route on entry and reveals the hidden city column', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await expect(page.getByRole('button', { name: '载入示例' })).toBeEnabled();
  const orders = await (await page.request.get('/api/v1/orders')).json();
  const token = (await (await page.request.get('/api/v1/session')).json()).token;
  const originalCity = orders.rows[59].hospital_city;
  orders.rows[59].hospital_city = '未维护城市';
  const saved = await page.request.put('/api/v1/orders', {
    headers: { 'X-ALDS-Token': token },
    data: { revision: orders.revision, rows: orders.rows },
  });
  expect(saved.ok()).toBeTruthy();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  const notice = page.locator('.review-notice');
  await expect(notice).toContainText('第 60 行「医院所在城市」');
  await expect(notice.getByRole('link')).toHaveAttribute('href', '/master-data#quotes');
  await notice.locator('.issue-target').click();
  const city = page.getByLabel('第 60 行医院所在城市', { exact: true });
  await expect(city).toBeFocused();
  await expect(city).toHaveAttribute('aria-invalid', 'true');
  await city.fill(originalCity);
  await expect(notice).toContainText('订单字段与主数据校验通过');
});

test('filters on close, sorts quantities numerically and pastes by displayed row order', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByRole('button', { name: '载入示例' })).toBeEnabled();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  const header = (label: string) =>
    page.locator('.review-grid th').filter({ hasText: label }).first();
  await header('方案编号').locator('.ant-table-filter-trigger').click();
  const menu = page.locator('.ant-table-filter-dropdown:visible');
  for (const id of ['P101', 'P102', 'P104']) await menu.getByText(id, { exact: true }).click();
  await page.getByText('当次发运订单明细').click();
  await expect(page.locator('.filter-status')).toContainText('3 / 64');
  await header('数量').click();
  const order = () =>
    page
      .locator('.review-grid .review-input.qty')
      .evaluateAll((nodes) => nodes.map((n) => (n as HTMLInputElement).value));
  await expect.poll(order).toEqual(['5', '8', '10']);
  const cell = page.getByLabel('第 2 行申请人', { exact: true });
  await cell.focus();
  await cell.evaluate((el) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData('text/plain', '首行\n次行');
    el.dispatchEvent(
      new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }),
    );
  });
  await expect(page.getByLabel('第 4 行申请人', { exact: true })).toHaveValue('次行');
  await header('数量').click();
  await expect.poll(order).toEqual(['10', '8', '5']);
  await header('数量').click();
  await expect.poll(order).toEqual(['10', '5', '8']);
  await page.getByText('清除列筛选').click();
  await expect(page.getByLabel('第 3 行申请人', { exact: true })).not.toHaveValue('次行');
});

test('opens and restores the 672px packing viewer', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  await page.getByRole('button', { name: '3D 预览' }).first().click({ timeout: 20000 });
  const dialog = page.getByRole('dialog', { name: '3D 装箱预览' });
  await expect(dialog).toHaveCSS('width', '672px');
  await expect
    .poll(async () => (await dialog.locator('.pv-scene').boundingBox())?.width)
    .toBeGreaterThan(650);
  await dialog.getByRole('button', { name: '全屏' }).click();
  await expect(dialog).toHaveCSS('width', page.viewportSize()!.width + 'px');
  await dialog.getByRole('button', { name: '还原' }).click();
  await expect(dialog).toHaveCSS('width', '672px');
  await page.setViewportSize({ width: 600, height: 800 });
  await expect(dialog).toHaveCSS('width', '600px');
});

test('shows merged groups, switches whole offers and reprices box selections', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  const first = page.locator('#order-block-0');
  await expect(page.locator('.result-table > thead th')).toHaveCount(9);
  await expect(page.locator('.cost-strip > div')).toHaveCount(4);
  await page.getByRole('button', { name: '展开全部' }).click();
  await expect(page.locator('#order-block-1 .box-detail')).toBeVisible();
  await page.getByRole('button', { name: '收起全部' }).click();
  await expect(first.locator('.box-detail')).toHaveCount(0);
  const search = page.getByLabel('搜索测算结果');
  await search.fill('P122');
  await first.getByRole('button', { name: /展开明细/ }).click();
  await expect(first.locator('.box-detail th')).toHaveText([
    'SAP 编码',
    '药品名称',
    '数量',
    '温区',
    '推荐箱型',
    '箱数',
    '箱组金额',
  ]);
  await expect(first.locator('.box-detail td[rowspan="3"]')).toHaveCount(4);
  await expect(first.locator('.order-state')).toHaveText('正常可发');
  await search.fill('P101');
  await first.getByRole('button', { name: /展开明细/ }).click();
  await first.locator('.offer-strip button').filter({ hasText: '生生物流' }).click();
  await expect(first.getByLabel(/承运供应商/)).toHaveValue('生生物流');
  await expect(first.locator('.order-cost b')).toHaveText('¥300.00');
  await expect(first.locator('.offer-strip [aria-pressed=true]')).toContainText('生生物流');
  await first.getByRole('button', { name: '恢复系统推荐' }).click();
  await page.getByRole('button', { name: '保留当前方案' }).click();
  await expect(first.locator('.order-cost b')).toHaveText('¥300.00');
  await first.getByRole('button', { name: '3D 预览' }).click();
  const viewer = page.getByRole('dialog', { name: '3D 装箱预览' });
  await viewer.getByRole('button', { name: '重新摆放' }).click();
  await expect(viewer.locator('.pv-plan.active')).toContainText('生生物流');
  await expect(viewer.locator('.pv-plan.active')).toContainText('300.00');
  await viewer.getByRole('button', { name: '关闭' }).click();
  await expect(first.locator('.order-cost b')).toHaveText('¥300.00');
  await first.getByRole('button', { name: '恢复系统推荐' }).click();
  await page.getByRole('button', { name: '确认恢复' }).click();
  await expect(first.locator('.order-cost b')).toHaveText('¥279.00');
  await first.getByLabel('推荐箱型').selectOption('BX56');
  await expect(first.locator('.order-cost b')).toHaveText('¥362.70');
  await expect(first.locator('.box-detail td.num:last-child small')).toHaveText('单价 ¥362.70');
  await expect(first.getByRole('button', { name: /查看箱组/ })).toHaveText('BX56 × 1');
  await first.getByRole('button', { name: '撤销本票修改' }).click();
  await expect(first.locator('.order-cost b')).toHaveText('¥279.00');
  await search.fill('P122');
  await page.getByRole('button', { name: /预警 \(/ }).click();
  await expect(page.getByText('没有匹配的订单', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: /全部状态/ }).click();
  await expect(first.locator('.order-cost b')).toHaveText('¥279.00');
});

test('filters by packing details without changing shipment scope', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  const current = page.locator('.cost-strip > div:first-child b');
  await expect(current).toContainText('¥', { timeout: 20000 });
  const amount = await current.innerText();
  const count = page.locator('.packing-filters output');
  await page.getByLabel('一票多药').check();
  await expect(count).toHaveText('显示 12 / 50 票');
  await page.getByLabel('一票多药').uncheck();
  await page.getByLabel('一票多箱').check();
  await expect(count).toHaveText('显示 8 / 50 票');
  await page.getByLabel('装载率大于百分之').fill('100');
  await expect(count).toHaveText('显示 0 / 50 票');
  await expect(current).toHaveText(amount);
  await page.getByRole('button', { name: '清空筛选' }).click();
  await expect(count).toHaveText('显示 50 / 50 票');
  await page.getByRole('button', { name: '异常优先' }).click();
  await page.getByRole('button', { name: '原订单顺序' }).click();
  await expect(page.getByLabel(/^发运 P101/)).toBeChecked();
  await expect(current).toHaveText(amount);
});
