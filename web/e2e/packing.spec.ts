import { expect, test } from '@playwright/test';
import { runSample } from './runSample';

test('loads a verified layout, animates it and switches supplier', async ({ page }) => {
  // A prior result test can leave this isolated server in sample mode.
  if ((await (await page.request.get('/api/v1/datasets')).json()).sample_mode) {
    const headers = {
      'X-ALDS-Token': (await (await page.request.get('/api/v1/session')).json()).token,
    };
    await page.request.delete('/api/v1/orders/sample', { headers });
  }
  const originalSuppliers: string[] = await (
    await page.request.get('/api/v1/datasets/suppliers')
  ).json();
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('示例数据').first()).toBeVisible();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('button', { name: '退出示例', exact: true }).click();
  await expect(page.getByRole('button', { name: '退出示例', exact: true })).toHaveCount(0);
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
  for (const name of ['XYZ', 'YXZ', 'XZY', 'YZX', 'ZXY', 'ZYX']) {
    await expect(page.getByRole('checkbox', { name, exact: true })).toBeChecked({
      checked: ['XYZ', 'YXZ', 'XZY', 'ZXY'].includes(name),
    });
  }
  for (const name of ['YXZ', 'XZY', 'ZXY']) {
    await page.getByRole('checkbox', { name, exact: true }).uncheck();
  }
  const save = page.getByRole('button', { name: /保存全部更改/ });
  await save.click();
  await expect(save).toBeDisabled();
  await page.goto('/order-verification');
  await runSample(page);
  // Simulate a new build removing all previously referenced assets.
  await page.route('**/assets/*', (route) => route.fulfill({ status: 404 }));
  await page.getByRole('button', { name: '3D 预览' }).first().click({ timeout: 20000 });
  const dialog = page.getByRole('dialog', { name: '3D 装箱预览' });
  await expect(dialog.locator('canvas,.pv-flat svg')).toBeVisible();
  await expect(dialog.locator('.pv-hud')).toContainText('空间利用率');
  await expect(dialog.locator('.pv-hud')).not.toContainText('本箱校验');
  await expect(dialog.locator('.pv-scene .pv-modes')).toBeVisible();
  const modes = dialog.getByRole('group', { name: '摆放方式' });
  const toggle = modes.getByRole('button', { name: /^摆放方式 / });
  const restore = modes.getByRole('button', { name: '还原摆放方式' });
  await expect(toggle).toHaveAccessibleName(/^摆放方式 1\/(?:[2-9]|10)$/);
  await expect(restore).toBeDisabled();
  const rows = dialog.locator('.pv-compare tbody tr');
  const count = await rows.count();
  const selected = dialog.locator('.pv-compare tr.pv-chosen td').first();
  const requests: string[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/bins/')) requests.push(request.url());
  });
  for (let i = 2; i <= count; i++) {
    await toggle.click();
    await expect(toggle).toHaveAccessibleName(`摆放方式 ${i}/${count}`);
    await expect(selected).toHaveText(`方式 ${i}`);
  }
  await toggle.click();
  await expect(toggle).toHaveAccessibleName(`摆放方式 1/${count}`);
  await expect(restore).toBeDisabled();
  await toggle.click();
  await expect(selected).toHaveText('方式 2');
  await expect(restore).toBeEnabled();
  await restore.click();
  await expect(selected).toHaveText('方式 1');
  await expect(restore).toBeDisabled();
  expect(requests).toEqual([]);
  await expect(dialog.getByText('货物碰撞')).toBeHidden();
  await dialog.getByText('校验明细', { exact: true }).click();
  await expect(dialog.getByText('货物碰撞')).toBeVisible();
  await expect(
    dialog.locator('.pv-check').filter({ hasText: /同款朝向一致|uniform_rotation/ }),
  ).toHaveCount(0);
  for (const name of ['允许方向', '上下底面对齐', '单盒完整承托', '从箱顶逐件装入']) {
    await expect(dialog.locator('.pv-check').filter({ hasText: name })).toContainText('✓ 通过');
  }
  await expect(dialog.getByText('Packvium 1.13.0', { exact: true })).toBeVisible();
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
  await expect(toggle).toHaveAccessibleName(/^摆放方式 1\/(?:[2-9]|10)$/);
  await expect(dialog.getByText('8 / 8 件').first()).toBeVisible();
  await toggle.click();
  await expect(toggle).toHaveAccessibleName(/^摆放方式 2\//);
  await dialog.getByText('摆放与空间参数', { exact: true }).click();
  await expect(dialog.getByText('130 mm', { exact: true })).toBeVisible();
  await dialog.getByText(/同箱对比/).click();
  const comparison = dialog.locator('.pv-compare');
  await expect(comparison.getByRole('button', { name: '按柱顶高差排序' })).toBeVisible();
  await expect(comparison.getByRole('button', { name: '按体积中心高度排序' })).toBeVisible();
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
  await restore.click();
  await expect(dialog.getByLabel('分层', { exact: true })).toHaveValue('');
  await expect(steps).toHaveValue('8');
  await expect(dialog.getByText(/智能推荐|居中均衡|分层整齐|紧凑低堆|原始布局/)).toHaveCount(0);
  await dialog.getByRole('button', { name: '关闭' }).click();

  await page.getByLabel('搜索测算结果').fill('P134');
  // P134 splits into two temperatures. Each carton has its own scene and timeline.
  await page
    .locator('.result-table tbody')
    .filter({ hasText: 'P134' })
    .getByRole('button', { name: '3D 预览' })
    .click();
  const tabs = dialog.getByRole('navigation', { name: '切换箱体' });
  await expect(tabs.getByRole('button')).toHaveCount(2);
  const firstBox = tabs.getByRole('button', { name: /第 1 箱/ });
  const secondBox = tabs.getByRole('button', { name: /第 2 箱/ });
  await expect(firstBox).toHaveAttribute('aria-pressed', 'true');
  await expect(dialog.getByText(/正在优化摆放/)).toHaveCount(0);
  const firstCount = Number(await steps.getAttribute('max'));
  const beforeSwitch = requests.length;
  await secondBox.click();
  await expect(secondBox).toHaveAttribute('aria-pressed', 'true');
  await expect(dialog.locator('.pv-detail-title')).toContainText('第 2 箱');
  await expect(dialog.locator('canvas,.pv-flat svg')).toHaveCount(1);
  await expect(dialog.getByText(/正在优化摆放/)).toHaveCount(0);
  await expect.poll(() => requests.length).toBe(beforeSwitch + 1);
  const secondCount = 5 - firstCount;
  await expect(steps).toHaveAttribute('max', String(secondCount));
  await dialog.getByRole('button', { name: '空箱' }).click();
  await expect(steps).toHaveValue('0');
  await dialog.getByRole('button', { name: '最终布局' }).click();
  await expect(steps).toHaveValue(String(secondCount));
  await expect(secondBox).toHaveAttribute('aria-pressed', 'true');
  await firstBox.click();
  await expect(steps).toHaveValue(String(firstCount));
  await expect(dialog.locator('.pv-detail-title')).toContainText('第 1 箱');
  expect(requests.length).toBe(beforeSwitch + 1);
  await dialog.getByRole('button', { name: '关闭' }).click();
  expect(errors).toEqual([]);
});

test('preserves fields across column changes and discards unsaved changes and retains saved choices after reload', async ({
  page,
}) => {
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  const dialog = page.locator('.portal-page');
  const inputs = dialog.locator('.review-input[data-index="0"]');
  await page.getByLabel('第 1 行申请人', { exact: true }).fill('test author');
  await expect(page.getByLabel('第 1 行方案编号', { exact: true })).toHaveValue('P101');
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
  await expect(page.locator('#strategy')).toHaveCount(0);
  await expect(page.getByText('允许多箱比价')).toHaveCount(0);
  await expect(page.locator('.mc-calculation')).toContainText('成本优先');
  await expect(page.locator('.mc-calculation')).toContainText('同时比较单箱和多箱方案');
  await page.locator('details.adv > summary').click();
  await page.getByText('添加产品规则').click();
  const saveSettings = page.getByRole('button', { name: /保存全部更改/ });
  await saveSettings.click();
  await expect(page.getByText('请选择药品', { exact: true })).toBeVisible();
  await page.getByText('恢复默认规则').click();
  await expect(page.getByText('移除产品规则')).toHaveCount(0);
  const limit = page.getByRole('switch', { name: '箱型时效限制' });
  await expect(limit).not.toBeChecked();
  await limit.click();
  await saveSettings.click();
  await expect(page.getByText('请至少选择一个受限箱型')).toBeVisible();
  const hours = page.locator('.mc-condition input.ant-input-number-input');
  await hours.fill('18.75');
  await page.locator('.mc-condition .ant-select').first().click();
  await page.locator('.ant-select-item-option:visible').filter({ hasText: '不超过' }).click();
  const picker = page.locator('.mc-box-picker');
  await picker.click();
  await page.locator('.ant-select-item-option:visible').filter({ hasText: 'BX28' }).first().click();
  await page.keyboard.press('Escape');
  await expect(picker).toContainText('BX28');
  const impact = page.locator('.mc-impact');
  await expect(impact).toContainText('条有效报价');
  const condition = page.locator('.mc-condition .ant-select').first();
  await condition.click();
  await page
    .locator('.ant-select-item-option:visible')
    .filter({ hasText: '区间 · 含两端' })
    .click();
  const upper = page.getByRole('spinbutton', { name: /上限小时数/ });
  await upper.fill('18.75');
  await saveSettings.click();
  await expect(page.getByText('须大于下限')).toBeVisible();
  await upper.fill('48');
  await expect(impact).toContainText('条有效报价');
  await condition.click();
  await page.locator('.ant-select-item-option:visible').filter({ hasText: '不超过' }).click();
  await expect(upper).toHaveCount(0);
  await limit.click();
  await page.locator('#mode').click();
  await page.locator('.ant-select-item-option').filter({ hasText: '标量模式' }).click();
  await saveSettings.click();
  await expect(saveSettings).toBeDisabled();
  await page.reload();
  await expect(page.locator('.parameter-fields')).toContainText('标量模式');
  await expect(picker).toContainText('BX28');
  await expect(hours).toHaveValue('18.75');
  await expect(page.locator('.mc-condition')).toContainText('不超过');
  await expect(limit).not.toBeChecked();
  await expect(page.locator('.mc-calculation')).toContainText('成本优先');
  await expect(saveSettings).toBeDisabled();
  await page.goto('/order-verification');
  await runSample(page);
  await expect(page.locator('.run-info')).toContainText('原单 50 票');
  const block = page.locator('#order-block-0');
  const supplier = block.locator('select').first();
  await expect(supplier).toHaveValue('中集冷云');
  await expect(page.getByRole('button', { name: '批量调整' })).toHaveCount(0);
  await block.getByRole('button', { name: /展开明细/ }).click();
  const count = block.getByLabel('箱数', { exact: true }).first();
  const previous = await block.locator('.order-cost b').innerText();
  await expect(count).toHaveAttribute('max', '10');
  await expect(block.locator('.order-cost small')).toHaveText('省 ¥21.00');
  // The unrestricted native solver uses one BX28. Even in scalar mode an
  // adjustment may not silently turn a two-box instruction into one box.
  await count.fill('2');
  await expect(block.getByRole('button', { name: '保留原值' })).toBeVisible();
  await expect(count).toHaveValue('1');
  await expect(block.locator('.order-cost b')).toHaveText(previous);
  await block.getByRole('button', { name: '保留原值' }).click();
  const box = block.getByLabel('推荐箱型', { exact: true });
  await box.selectOption('BX56');
  await expect(block.getByText('调整预览')).toBeVisible();
  await expect(block.locator('.order-cost small:not(.preview-change)')).not.toHaveText('省 ¥21.00');
  await expect(block.locator('.order-cost b')).not.toHaveText(previous);
  await expect(block.locator('.box-detail td.num:last-child b')).toHaveText(
    await block.locator('.order-cost b').innerText(),
  );
  await count.focus();
  const results = page.locator('.decision-scroll');
  await results.evaluate((el) => (el.scrollTop = el.scrollHeight));
  await expect(page.locator('#order-block-49')).toBeInViewport();
  await expect(count).toBeFocused();
  await results.evaluate((el) => (el.scrollTop = 0));
  await expect(box).toHaveValue('BX56');
  await count.press('Enter');
  await expect(block.getByText('调整预览')).toBeVisible();
  await page.reload();
  await block.getByRole('button', { name: /展开明细/ }).click();
  await expect(box).toHaveValue('BX56');
  await page.getByRole('button', { name: '撤销本票调整' }).click();
  await expect(box).toHaveValue('BX28');
  await expect(block.locator('.order-cost small')).toHaveText('省 ¥21.00');
  await supplier.selectOption('华冷医药物流');
  await page.getByRole('button', { name: /保存本票调整/ }).click();
  await expect(block.getByText('已保存', { exact: true })).toBeVisible();
  await page.reload();
  await expect(supplier).toHaveValue('华冷医药物流');
  await expect(block.getByText('已保存', { exact: true })).toBeVisible();
});

test('edits zones, supplier boxes and route quotes in an isolated draft and guards references', async ({
  page,
}) => {
  await page.goto('/data-preparation');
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
  await expect(page.locator('.mc-table.zones')).toBeVisible();
  const save = page.getByRole('button', { name: /保存全部更改/ });
  await expect(save).toBeDisabled();
  await page.getByText('新增一行').click();
  const row = page.locator('tbody tr').first();
  await expect(page.getByRole('button', { name: '批量导入 Excel' })).toHaveCount(0);
  for (const [i, v] of ['5-15℃', '控温', '5', '15', '不可混装'].entries())
    await row.getByRole('textbox').nth(i).fill(v);
  await expect(row).toHaveClass(/\bchanged\b/);
  const geo = page.getByRole('link', { name: /箱型规格/ });
  await geo.click();
  await expect(page.locator('.ant-modal-confirm')).toHaveCount(0);
  await page.getByRole('link', { name: /运输温区/ }).click();
  await expect(page.getByLabel('温区标签 第1行')).toHaveValue('5-15℃');
  await geo.click();
  await expect(page.locator('.mc-table.geo')).toBeVisible();
  await page.getByText('新增一行').click();
  await expect(row.getByRole('textbox')).toHaveCount(5);
  for (const [i, v] of ['测试物流', '8L', '200', '200', '200'].entries())
    await row.getByRole('textbox').nth(i).fill(v);
  await row.locator('select').selectOption('5-15℃');
  await expect(row.locator('output')).toHaveText('8');
  await expect(row).toContainText('可用');
  await expect(save).toContainText('2');
  await save.click();
  await expect(save).toHaveText('保存全部更改');
  await page.reload();
  await expect(row.locator('select')).toHaveValue('5-15℃');
  await page.getByRole('link', { name: /供应商报价/ }).click();
  await expect(page.locator('.mc-table.quotes')).toBeVisible();
  await page.getByText('新增一行').click();
  for (const [i, v] of ['苏州', '广州', '86.505', '36'].entries())
    await row.getByRole('textbox').nth(i).fill(v);
  await row.getByLabel('供应商 第1行').selectOption('测试物流');
  await row.getByLabel('运输温区 第1行').selectOption('5-15℃');
  await row.getByLabel('箱型 第1行').selectOption('8L');
  await expect(row).toContainText('可用');
  await save.click();
  await expect(save).toHaveText('保存全部更改');
  await expect(row.getByLabel('价格（元/箱） 第1行')).toHaveValue('86.505');
  await expect(row.getByLabel('时效（h） 第1行')).toHaveValue('36');
  await geo.click();
  await expect(page.locator('.mc-table.geo')).toBeVisible();
  await row.getByRole('button').click();
  await expect(page.locator('.ant-modal-confirm')).toContainText('被供应商报价引用');
  await page.getByRole('button', { name: '知道了' }).click();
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
  const apply = drawer.getByRole('button', { name: /应用到编辑表格（1 条）/ });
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

test('resolves conflicts, confirms updates, checks import history and edits filtered rows in bulk', async ({
  page,
}) => {
  await page.goto('/master-data#pv');
  const upload = (rows: string[]) =>
    page.locator('input[type=file]').setInputFiles({
      name: '物料.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from(
        ['物料编码,药品/物料名称,默认存储温区,长（mm）,宽（mm）,高（mm）', ...rows].join('\n'),
      ),
    });
  const first = 'DRAFT-101,试剂,2-8℃,120,50,10';
  const second = 'DRAFT-102,试纸,2-8℃,100,,10';
  const save = page.getByRole('button', { name: /保存全部更改/ });
  const drawer = page.getByRole('dialog', { name: '批量导入预览' });
  await upload([first, second, first.replace('120', '125')]);
  await expect(drawer.getByText('文件内同一业务键内容冲突')).toHaveCount(2);
  await drawer.getByLabel('从本次导入移除 第3行').click();
  await drawer.getByRole('button', { name: /应用到编辑表格（2 条）/ }).click();
  await save.click();
  await expect(save).toHaveText('保存全部更改');
  await upload([first.replace('120', '0'), second]);
  await expect(drawer.getByRole('alert')).toContainText('有效尺寸将被零值或空值覆盖（DRAFT-101）');
  await drawer.getByLabel('长（mm） 第1行').fill('150');
  await expect(drawer.getByRole('alert')).toHaveCount(0);
  await expect(drawer).toContainText('更新 1 条，跳过 1 条');
  await expect(drawer).toContainText('原值 120');
  const apply = drawer.getByRole('button', { name: /应用到编辑表格（1 条）/ });
  await apply.click();
  await page
    .locator('.ant-modal-confirm')
    .last()
    .getByRole('button', { name: /取\s*消/ })
    .click();
  await expect(drawer).toBeVisible();
  await apply.click();
  await page
    .locator('.ant-modal-confirm')
    .last()
    .getByRole('button', { name: /确\s*定/ })
    .click();
  await save.click();
  await expect(save).toHaveText('保存全部更改');
  await page.getByRole('button', { name: '操作日志' }).click();
  const history = page.getByRole('dialog', { name: '操作日志' });
  const change = history
    .locator('tbody tr')
    .filter({ hasText: 'DRAFT-101' })
    .filter({ hasText: '修改' });
  await expect(change).toContainText('批量导入');
  await expect(change).toContainText('120 → 150');
  await history.getByRole('button', { name: '关闭' }).click();
  await page.getByRole('searchbox').fill('DRAFT-10');
  await expect(page.locator('tbody tr')).toHaveCount(2);
  await expect(page.locator('tbody')).toContainText('待补尺寸');
  await page.getByLabel('全选筛选结果').check();
  await page.getByLabel('批量修改字段').selectOption('width_mm');
  await page.getByLabel('批量修改值').fill('75');
  await page.getByRole('button', { name: '批量修改' }).click();
  await page
    .locator('.ant-modal-confirm')
    .last()
    .getByRole('button', { name: /确\s*定/ })
    .click();
  await expect(page.locator('tbody')).not.toContainText('待补尺寸');
  await expect(save).toContainText('2');
  await page.getByLabel('全选筛选结果').check();
  await page.getByRole('button', { name: '批量删除' }).click();
  await page
    .locator('.ant-modal-confirm')
    .last()
    .getByRole('button', { name: /确\s*定/ })
    .click();
  await page.getByRole('button', { name: '撤销删除' }).click();
  await expect(page.getByLabel('宽（mm） 第2行')).toHaveValue('75');
  await page.getByLabel('宽（mm） 第1行').fill('0');
  await save.click();
  await expect(page.locator('.ant-modal-confirm').last()).toContainText(
    '有效尺寸将被零值或空值覆盖（DRAFT-101）',
  );
  await page.locator('.ant-modal-confirm').last().getByRole('button', { name: '返回检查' }).click();
  await expect(save).toBeEnabled();
  await expect(page.getByLabel('宽（mm） 第1行')).toHaveValue('0');
});

test('allows all order columns to be edited and locks the selected shipment only', async ({
  page,
}) => {
  await page.goto('/data-preparation');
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
        return ['line', 'plan_id', 'center_id'].every(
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
  await page.getByRole('button', { name: '定位错误', exact: true }).click();
  await expect(page.locator('.portal-footer').getByRole('alert')).toContainText('正整数');
  await expect(page.getByLabel('第 1 行数量', { exact: true })).toBeFocused();
  await page.getByLabel('第 1 行数量', { exact: true }).fill('10');
  await expect(page.getByRole('button', { name: '保存并开始测算' })).toBeEnabled();
  await page.getByRole('button', { name: /保存订单/ }).click();
  await expect(page.getByText('订单已保存', { exact: true })).toBeVisible();
  await page.getByText('修改始发地/供应商').click();
  await expect(page.getByRole('dialog')).toContainText('参选供应商');
  await page.keyboard.press('Escape');
  await expect(author).toHaveValue('核对测试');
  await scroll(6000);
  await expect(last).toHaveValue('00100');
  await runSample(page);
  await page.getByLabel(/^发运 P101/).uncheck();
  await page.getByRole('button', { name: '保存发运范围' }).click();
  await expect(page.locator('.decision .portal-footer')).toContainText('已勾选 49 / 50');
  await page.reload();
  await expect(page.locator('.decision .portal-footer')).toContainText('已勾选 49 / 50');
  await expect(page.getByLabel(/^发运 P101/)).not.toBeChecked();
  await page.goto('/order-verification');
  await expect(page).toHaveURL(/simulation-results/);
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
  const review = page.getByRole('button', { name: '确认发运' });
  await review.click();
  await page.getByRole('button', { name: '返回修改', exact: true }).click();
  await expect(page.getByLabel(/^发运 P101/)).toBeEnabled();
  await review.click();
  await page.getByRole('button', { name: '确认并锁定 49 票' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('49 票');
  for (const name of ['下载模拟结果 Excel', '下载预约单 Excel', '下载剩余订单', '全部下载 ZIP']) {
    const download = page.waitForEvent('download');
    await dialog.getByText(name).click();
    expect((await download).suggestedFilename()).toMatch(/^示例-/);
    expect(await (await download).failure()).toBeNull();
  }
  await page.keyboard.press('Escape');
  await page.reload();
  await expect(page.locator('.decision .portal-footer')).toContainText('已确认 49 / 50');
  await expect(page.getByLabel(/^发运 P101/)).toHaveCount(0);
  const savings = await page.locator('.cost-strip > div:last-child b').innerText();
  await page.locator('.dispatch-brand').click();
  await expect(page.locator('.dispatch-batch')).toHaveCount(0);
  await page.getByRole('button', { name: /查看示例结果/ }).click();
  await expect(page.getByText('已确认锁定')).toBeVisible();
  await page.reload();
  await expect(page.locator('.decision .portal-footer')).toContainText('已确认 49 / 50');
  await expect(page.getByLabel(/^发运 P101/)).toHaveCount(0);
  await expect(page.locator('.cost-strip > div:last-child b')).toHaveText(savings);
  await page.locator('.back-review').click();
  await expect(page.getByRole('button', { name: /查看示例结果/ })).toBeVisible();
});

test('pastes a rectangle across virtual rows and rejects overflow atomically', async ({ page }) => {
  await page.goto('/data-preparation');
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
  await expect(page.getByText('订单已保存', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '定位错误', exact: true }).click();
  const invalid = page.getByLabel('第 60 行医院名称', { exact: true });
  await expect(invalid).toBeFocused();
  await invalid.fill('0059');
  await page.getByRole('button', { name: /保存订单/ }).click();
  await expect(page.getByText('订单已保存', { exact: true })).toBeVisible();
  const saved = await (await page.request.get('/api/v1/orders')).json();
  expect(saved.rows[63]).toMatchObject({
    submitter: '申请63',
    hospital_name: '0063',
    plan_id: 'P150',
  });
});

test('checks unsaved cells and locates filtered and hidden errors before calculation', async ({
  page,
}) => {
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await expect(page.getByText('已载入 64 行 / 50 票订单')).toBeVisible();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  const ok = page.getByText('50 票可测算');
  await expect(ok).toBeVisible();
  const qty = page.getByLabel('第 1 行数量', { exact: true });
  await qty.fill('0');
  await expect(qty).toHaveAttribute('aria-description', '数量必须为正整数');
  await qty.fill('7');
  const sap = page.getByLabel('第 1 行SAP 编码', { exact: true });
  const initial = await sap.inputValue();
  await sap.fill('UNKNOWN-SKU');
  await expect(sap).toHaveAttribute('aria-description', /缺少产品尺寸 UNKNOWN-SKU/);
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
  await page.getByRole('button', { name: '查看问题' }).click();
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
  await page.goto('/data-preparation');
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
  await page.getByRole('button', { name: '查看问题' }).click();
  const notice = page.locator('.issue-drawer');
  await expect(notice).toContainText('第 60 行「医院所在城市」');
  await expect(notice.getByRole('link')).toHaveAttribute('href', '/clinical/master-data#quotes');
  await notice
    .getByRole('button', { name: /第 60 行「医院所在城市」/ })
    .first()
    .click();
  const city = page.getByLabel('第 60 行医院所在城市', { exact: true });
  await expect(city).toBeFocused();
  await expect(city).toHaveAttribute('aria-invalid', 'true');
  await city.fill(originalCity);
  await expect(page.locator('.review-notice')).toContainText('50 票可测算');
});

test('filters on close, sorts quantities numerically and pastes by displayed row order', async ({
  page,
}) => {
  await page.goto('/data-preparation');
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
  await page.getByText('清除筛选').click();
  await expect(page.getByLabel('第 3 行申请人', { exact: true })).not.toHaveValue('次行');
});

test('宽屏核验同时展示画布与承运方案，支持全屏和窄屏还原', async ({ page }) => {
  // Exercise a single verified layout, including aliases for older clients.
  await page.route('**/packing-jobs/*/plans/*/bins/*', async (route) => {
    const response = await route.fetch();
    const detail = await response.json();
    const { variant_1, compact, balanced, layered, floor } = detail.layouts;
    await route.fulfill({
      response,
      json: { ...detail, layouts: { variant_1, compact, balanced, layered, floor } },
    });
  });
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await runSample(page);
  await page.getByRole('button', { name: '3D 预览' }).first().click({ timeout: 20000 });
  const dialog = page.getByRole('dialog', { name: '3D 装箱预览' });
  await expect(dialog).toHaveCSS('width', '1120px');
  await expect(dialog.locator('.pv-plan').first()).toBeInViewport({ ratio: 1 });
  await expect(dialog.getByRole('button', { name: '俯视' })).toBeInViewport({ ratio: 1 });
  const modes = dialog.getByRole('group', { name: '摆放方式' });
  await expect(modes.getByText('暂无其他可行摆法')).toBeVisible();
  await expect(modes.getByRole('button', { name: '摆放方式 1/1' })).toBeDisabled();
  await expect(modes.getByRole('button', { name: '还原摆放方式' })).toBeDisabled();
  await expect
    .poll(async () => (await dialog.locator('.pv-scene').boundingBox())?.width)
    .toBeGreaterThan(650);
  await dialog.getByRole('button', { name: '全屏' }).click();
  await expect(dialog).toHaveCSS('width', page.viewportSize()!.width + 'px');
  await dialog.getByRole('button', { name: '还原', exact: true }).click();
  await expect(dialog).toHaveCSS('width', '1120px');
  await page.setViewportSize({ width: 600, height: 800 });
  await expect(dialog).toHaveCSS('width', '600px');
});

test('WebGL 实例化绘制混装货物，切换视角和外壳后仍可选取、剖切', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => {
    if (message.type() === 'error' && /WebGL|THREE|shader/i.test(message.text()))
      errors.push(message.text());
  });

  // An attached canvas alone doesn't prove that the cargo shader compiled and drew a batch.
  await page.addInitScript(() => {
    const gl = WebGL2RenderingContext.prototype;
    const draw = gl.drawElementsInstanced;
    gl.drawElementsInstanced = function (...args) {
      draw.call(this, ...args);
      if (
        args[0] === this.TRIANGLES &&
        args[1] === 36 && // The cargo cubes, excluding the instanced container edges.
        this.canvas instanceof HTMLCanvasElement &&
        !this.getParameter(this.DRAW_FRAMEBUFFER_BINDING)
      ) {
        this.canvas.dataset.instances = String(args[4]);
      }
    };
  });

  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await runSample(page);
  await page.getByLabel('搜索测算结果').fill('P122');
  await page
    .locator('.result-table tbody')
    .filter({ hasText: 'P122' })
    .getByRole('button', { name: '3D 预览' })
    .click();
  const viewer = page.getByRole('dialog', { name: '3D 装箱预览' });
  const canvas = viewer.locator('canvas');
  await expect(canvas).toHaveAttribute('data-instances', '27');
  const top = viewer.getByRole('button', { name: '俯视', exact: true });
  await top.click();
  await expect(top).toHaveAttribute('aria-pressed', 'true');
  await viewer.getByLabel('外壳').uncheck();

  // The solver may place a seam at the centre, so try adjacent points too.
  const selected = viewer.getByRole('heading', { name: /选中货物/ });
  const { width, height } = (await canvas.boundingBox())!;
  for (const [x, y] of [
    [0.5, 0.5],
    [0.44, 0.56],
    [0.56, 0.44],
  ]) {
    await canvas.click({ position: { x: width * x, y: height * y } });
    if (await selected.isVisible()) break;
  }
  await expect(selected).toBeVisible();

  const sku = viewer.getByLabel('高亮 SAP');
  await sku.selectOption({ index: 1 });
  await viewer.getByLabel('仅显示选中 SAP').check();
  await expect(viewer.getByRole('heading', { name: /筛选结果/ })).toBeVisible();
  await sku.selectOption('');

  await viewer.getByText('摆放与空间参数', { exact: true }).click();
  const cut = viewer.getByLabel('水平剖切');
  await cut.press('Home');
  await expect(viewer.getByText(/没有符合筛选条件的货物/)).toBeVisible();
  await cut.press('End');
  await viewer.getByRole('button', { name: '空箱' }).click();
  await viewer.getByRole('button', { name: '下一步' }).click();
  await expect(canvas).toHaveAttribute('data-instances', '1');
  await viewer.getByRole('button', { name: '最终布局' }).click();
  await expect(canvas).toHaveAttribute('data-instances', '27');
  expect(errors).toEqual([]);
});

test('shows merged groups, switches whole offers and reprices box selections', async ({ page }) => {
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await runSample(page);
  const first = page.locator('#order-block-0');
  await expect(page.locator('.result-table > thead th')).toHaveCount(8);
  await expect(page.locator('.cost-strip > div')).toHaveCount(2);
  await page.getByRole('button', { name: '展开全部' }).click();
  await expect(page.locator('#order-block-1 .box-detail')).toBeVisible();
  await page.getByRole('button', { name: '收起全部' }).click();
  await expect(first.locator('.box-detail')).toHaveCount(0);
  const search = page.getByLabel('搜索测算结果');
  await search.fill('P122');
  await first.getByRole('button', { name: /展开明细/ }).click();
  await expect(first.getByRole('button', { name: /查看箱组/ })).toHaveText('BX56 × 1');
  await expect(first.locator('.order-cost b')).toHaveText('¥241.80');
  await expect(first.getByText('同箱型报价')).toHaveCount(0);
  await expect(first.locator('.order-cost small')).toHaveText('省 ¥18.20');
  await expect(first.locator('.box-detail th')).toHaveText([
    'SAP 编码',
    '药品名称 / 温区',
    '数量',
    '推荐箱型',
    '箱数',
    '箱组金额',
  ]);
  await expect(first.locator('.box-detail td[rowspan="3"]')).toHaveCount(3);
  await expect(first.locator('.order-state')).toHaveText('正常可发');
  await search.fill('P101');
  await first.getByRole('button', { name: /展开明细/ }).click();
  const offers = first.locator('.offer-strip > button');
  await expect(offers.first()).toContainText('最低');
  await expect(offers.filter({ hasText: '生生物流' })).toContainText('+¥21.00');
  await offers.filter({ hasText: '生生物流' }).click();
  await page.getByRole('button', { name: /保存本票调整/ }).click();
  await expect(first.getByText('已保存', { exact: true })).toBeVisible();
  await expect(first.getByLabel(/承运供应商/)).toHaveValue('生生物流');
  await expect(first.locator('.order-cost b')).toHaveText('¥300.00');
  await expect(first.locator('.offer-strip [aria-pressed=true]')).toContainText('生生物流');
  await expect(first.locator('.order-cost small')).toHaveText('超 ¥21.00');
  await expect(first.getByText('同箱型报价')).toHaveCount(0);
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
  await first.getByLabel('推荐箱型', { exact: true }).selectOption('BX56');
  await expect(first.locator('.order-cost b')).toHaveText('¥362.70');
  await expect(first.locator('.box-detail td.num:last-child')).toHaveAttribute(
    'title',
    '单价 ¥362.70',
  );
  await expect(first.getByRole('button', { name: /查看箱组/ })).toHaveText('BX56 × 1');
  await page.getByRole('button', { name: '撤销本票调整' }).click();
  await expect(first.locator('.order-cost b')).toHaveText('¥279.00');
  await search.fill('P122');
  await page.getByRole('button', { name: '订单筛选' }).click();
  await page.getByLabel('筛选测算结果').selectOption('alerts');
  await expect(page.getByText('没有匹配的订单', { exact: false })).toBeVisible();
  await page.getByLabel('筛选测算结果').selectOption('all');
  await expect(search).toHaveValue('P122');
  await expect(first).toContainText('P122');
  await expect(first.locator('.order-cost b')).toHaveText('¥241.80');
  await page.getByRole('button', { name: '清空筛选' }).click();
  await expect(search).toHaveValue('');
  await expect(first).toContainText('P101');
  await expect(first.locator('.order-cost b')).toHaveText('¥279.00');
});

test('filters by packing details without changing shipment scope', async ({ page }) => {
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await runSample(page);
  const current = page.locator('.cost-strip > div:first-child b');
  await expect(current).toContainText('¥', { timeout: 20000 });
  const amount = await current.innerText();
  const count = page.locator('.packing-filters output');
  await page.getByRole('button', { name: '订单筛选' }).click();
  await page.getByLabel('一票多药').check();
  await expect(count).toHaveText('显示 12 / 50 票');
  await page.getByLabel('一票多药').uncheck();
  await page.getByLabel('一票多箱').check();
  await expect(count).toHaveText('显示 8 / 50 票');
  const limit = page.getByLabel('装载率大于百分之');
  for (const value of ['101', '-1']) {
    await limit.fill(value);
    await expect(limit).toHaveAttribute('aria-invalid', 'true');
    await expect(count).toHaveText('显示 0 / 50 票');
    await expect(page.getByLabel('全选当前筛选结果')).toBeDisabled();
  }
  await limit.fill('100');
  await expect(limit).toHaveAttribute('aria-invalid', 'false');
  await expect(count).toHaveText('显示 0 / 50 票');
  await expect(current).toHaveText(amount);
  await page.getByRole('button', { name: '清空筛选' }).click();
  await expect(count).toHaveText('显示 50 / 50 票');
  await page.keyboard.press('Escape');
  const priority = page.getByRole('button', { name: '异常优先' });
  await priority.click();
  await expect(priority).toHaveAttribute('aria-pressed', 'true');
  await priority.click();
  await expect(priority).toHaveAttribute('aria-pressed', 'false');
  await expect(page.getByLabel(/^发运 P101/)).toBeChecked();
  await expect(current).toHaveText(amount);
});

test('renders the frozen bill before optimization and keeps it on preview failure', async ({
  page,
}) => {
  let requests = 0;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/packing-jobs/*/plans/*/bins/*', async (route) => {
    requests++;
    await gate;
    await route.fulfill({ status: 503, json: { message: '优化超时' } });
  });
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await runSample(page);
  expect(requests).toBe(0);
  await page.getByRole('button', { name: '3D 预览' }).first().click();
  const dialog = page.getByRole('dialog', { name: '3D 装箱预览' });
  const hud = dialog.locator('.pv-hud');
  try {
    await expect(dialog.getByText(/正在优化摆放/)).toBeVisible();
    await expect(hud).toBeVisible();
    await expect.poll(() => requests).toBe(1);
  } finally {
    release();
  }
  await expect(dialog.getByText(/正在优化摆放/)).toHaveCount(0);
  await expect(hud).toBeVisible();
  const canceled = page.waitForRequest(
    (req) => req.method() === 'DELETE' && req.url().includes('/packing-jobs/'),
  );
  await dialog.getByRole('button', { name: '关闭' }).click();
  await canceled;
});

test('four identical cartons use separate top buttons and load only the selected carton', async ({
  page,
}) => {
  const requested: string[] = [];
  await page.route('**/packing-jobs/*/plans/*/original', async (route) => {
    const response = await route.fetch();
    const [bin] = await response.json();
    const cartons = Array.from({ length: 4 }, (_, i) => ({ ...bin, bin_id: 'carton-' + (i + 1) }));
    await page.route('**/packing-jobs/*/plans/*/bins/*', async (detail) => {
      const id = detail.request().url().split('/').pop()!;
      requested.push(id);
      await detail.fulfill({ json: cartons.find((c) => c.bin_id === id) });
    });
    await route.fulfill({ response, json: cartons });
  });
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await runSample(page);
  await page.getByRole('button', { name: '3D 预览' }).first().click();
  const dialog = page.getByRole('dialog', { name: '3D 装箱预览' });
  const tabs = dialog.getByRole('navigation', { name: '切换箱体' });
  await expect(tabs.getByRole('button')).toHaveCount(4);
  await expect.poll(() => requested).toEqual(['carton-1']);
  await expect(dialog.getByText(/正在优化摆放/)).toHaveCount(0);
  await page.setViewportSize({ width: 600, height: 800 });
  await tabs.getByRole('button', { name: /第 4 箱/ }).click();
  await expect(dialog.getByRole('main', { name: '第 4 箱，共 4 箱' })).toBeVisible();
  await expect(dialog.locator('canvas,.pv-flat svg')).toHaveCount(1);
  await expect.poll(() => requested).toEqual(['carton-1', 'carton-4']);
  await expect(dialog.getByText(/正在优化摆放/)).toHaveCount(0);
  await tabs.getByRole('button', { name: /第 1 箱/ }).click();
  await expect(dialog.getByRole('main', { name: '第 1 箱，共 4 箱' })).toBeVisible();
  expect(requested).toEqual(['carton-1', 'carton-4']);
});

test('progressive preview waits for consent and stops after a good second layout', async ({
  page,
}) => {
  const stages: string[] = [];
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/packing-jobs/*/plans/*/bins/*', async (route) => {
    const stage = new URL(route.request().url()).searchParams.get('stage') ?? '0';
    stages.push(stage);
    const response = await route.fetch();
    const detail = await response.json();
    if (stage === '1') await gate;
    const first = detail.layouts.variant_1;
    const next = detail.layouts.variant_2;
    await route.fulfill({
      response,
      json: {
        ...detail,
        layouts: { variant_1: first, variant_2: next },
        recommended_mode: stage === '0' ? 'variant_1' : 'variant_2',
        preview_rank: stage === '0' ? [2, 100] : [0, 80],
        search_depth: stage === '0' ? 2 : 0,
      },
    });
  });
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await runSample(page);
  await page.getByRole('button', { name: '3D 预览' }).first().click();
  const viewer = page.getByRole('dialog', { name: '3D 装箱预览' });
  const slider = viewer.getByLabel('装箱步骤');
  try {
    await expect(viewer.getByText('正在比较更多摆法…')).toBeVisible();
    await viewer.getByRole('button', { name: '空箱' }).click();
    await expect(slider).toHaveValue('0');
  } finally {
    release();
  }
  const apply = viewer.getByRole('button', { name: '查看更优摆法' });
  await expect(apply).toBeVisible({ timeout: 10000 });
  await expect(slider).toHaveValue('0');
  await apply.click();
  await expect(apply).toHaveCount(0);
  await expect(slider).not.toHaveValue('0');
  expect(stages).toEqual(['0', '1']);
});
