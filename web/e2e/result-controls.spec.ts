import { expect, test, type Page } from '@playwright/test';
import { runSample } from './runSample';

async function sampleResults(page: Page) {
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await runSample(page);
  return page.locator('#order-block-0');
}

test('显示待维护提示时，末票展开后明细对齐且不被底栏遮挡', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.route('**/api/v1/simulations', async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: { ...(await response.json()), pending_orders: { P151: ['线路待维护'] } },
    });
  });
  await sampleResults(page);
  await expect(page.getByText(/1 票待维护/)).toBeVisible();
  await page.locator('.decision-scroll').evaluate((el) => (el.scrollTop = el.scrollHeight));
  const last = page.locator('#order-block-49');
  await last.getByRole('button', { name: /展开明细/ }).click();
  const line = last.locator('.box-detail tbody tr').last();
  await expect(line).toBeInViewport({ ratio: 1 });
  const footer = await page.locator('.portal-footer').boundingBox();
  const bounds = await line.boundingBox();
  expect(bounds!.y + bounds!.height).toBeLessThan(footer!.y);
  const centers = await line.locator('td.num b, select, input').evaluateAll((fields) =>
    fields.map((field) => {
      const rect = field.getBoundingClientRect();
      return rect.top + rect.height / 2;
    }),
  );
  expect(centers).toHaveLength(4);
  expect(Math.max(...centers) - Math.min(...centers)).toBeLessThan(2);
});

test('结果表按整票筛选排序，明细按可见行合并，发运范围保持不变', async ({ page }) => {
  const first = await sampleResults(page);
  const total = page.locator('.cost-strip > div:first-child b');
  await expect(total).toContainText('¥');
  const amount = await total.innerText();
  const sort = page.getByRole('button', { name: '按方案 / 明细排序' });
  await sort.click();
  await sort.click();
  await expect(first).toContainText('P150');
  await page.getByRole('button', { name: '筛选方案 / 明细' }).click();
  const choices = page.getByRole('group', { name: '方案 / 明细筛选选项' });
  await choices.getByRole('searchbox').fill('P122');
  await choices.getByRole('checkbox', { name: 'P122' }).check();
  await choices.getByRole('button', { name: '确定' }).click();
  await expect(page.locator('.packing-filters output')).toHaveText('显示 1 / 50 票');
  await expect(first.getByLabel(/^发运 P122/)).toBeChecked();
  const selectMatches = page.getByLabel('全选当前筛选结果');
  await selectMatches.uncheck();
  await expect(page.locator('.portal-footer')).toContainText('49 / 50');
  await selectMatches.check();
  await expect(page.locator('.portal-footer')).toContainText('50 / 50');
  await first.getByRole('button', { name: /展开明细/ }).click();
  await expect(first.locator('.box-detail td[rowspan="3"]')).toHaveCount(3);
  await expect(first.locator('.drug-name .temp-dot')).toHaveCount(3);
  await first.getByRole('button', { name: '筛选SAP 编码' }).click();
  const drugs = page.getByRole('group', { name: 'SAP 编码筛选选项' });
  await drugs.getByRole('checkbox').first().check();
  await drugs.getByRole('button', { name: '确定' }).click();
  await expect(first.locator('.box-detail td[rowspan="1"]')).toHaveCount(3);
  await first.getByRole('button', { name: '清空明细筛选' }).click();
  await expect(first.locator('.box-detail td[rowspan="3"]')).toHaveCount(3);
  await expect(total).toHaveText(amount);
});

test('人工修改逐格高亮，自动报价不标记，撤销和恢复后清除标记', async ({ page }) => {
  const first = await sampleResults(page);
  await first.getByRole('button', { name: /展开明细/ }).click();
  await first.getByRole('combobox', { name: '推荐箱型', exact: true }).selectOption('BX56');
  const marker = first.locator('[data-manual-change]');
  await expect(marker).toHaveAttribute('data-manual-change', 'box_id');
  await expect(marker).toHaveAttribute('title', /BX28/);
  await expect(first.locator('.order-cost b')).toHaveText('¥362.70');
  await page.getByRole('button', { name: '撤销本票修改' }).click();
  await expect(marker).toHaveCount(0);

  const adjust = first.getByRole('button', { name: /调整单价|人工指定/ });
  await adjust.click();
  const dialog = page.getByRole('dialog', { name: /调整订单/ });
  const price = dialog.getByRole('textbox', { name: /人工单价/ });
  await price.fill('123.45');
  await dialog.getByRole('button', { name: '预览', exact: true }).click();
  await expect(dialog.locator('[data-manual-change="unit_price"]')).toBeVisible();
  await dialog.getByRole('button', { name: '保存', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(marker).toHaveText('单价 ¥123.45');
  await expect(first.locator('.order-cost b')).toHaveText('¥123.45');
  await expect(first.getByText('含人工价')).toBeVisible();
  await expect(first.locator('.order-cost small')).toHaveText('省 ¥176.55');
  await expect(first.getByText('同箱型报价')).toHaveCount(0);

  await adjust.click();
  await price.clear();
  await dialog.getByRole('button', { name: '保存', exact: true }).click();
  await expect(first.locator('.order-cost b')).toHaveText('¥279.00');
  await expect(first.getByText('含人工价')).toHaveCount(0);
  await expect(marker).toHaveCount(0);
  await first.getByRole('combobox', { name: /承运供应商/ }).selectOption('生生物流');
  await expect(marker).toHaveAttribute('data-manual-change', 'supplier_id');
  await page.getByRole('button', { name: '保存订单', exact: true }).click();
  await page.getByRole('button', { name: '订单筛选' }).click();
  await page.getByLabel('筛选测算结果').selectOption('modified');
  await page.getByRole('button', { name: '完成', exact: true }).click();
  await expect(page.locator('.packing-filters output')).toHaveText('显示 1 / 50 票');
  await first.getByRole('button', { name: '恢复系统推荐' }).click();
  await page.getByRole('button', { name: '确认恢复' }).click();
  await expect(page.locator('.packing-filters output')).toHaveText('显示 0 / 50 票');
});

test('只调筛选后的温区单价，其他温区保留报价并参与整票计算', async ({ page }) => {
  const first = await sampleResults(page);
  await page.getByLabel('搜索测算结果').fill('P115');
  await first.getByRole('button', { name: /展开明细/ }).click();
  await first.getByRole('button', { name: '调整单价' }).click();
  const dialog = page.getByRole('dialog', { name: /调整订单/ });
  await dialog.getByRole('button', { name: '按温区排序' }).click();
  await dialog.getByRole('button', { name: '筛选温区' }).click();
  const options = page.getByRole('group', { name: '温区筛选选项' });
  await options.getByRole('checkbox', { name: '2-8℃' }).check();
  await options.getByRole('button', { name: '确定' }).click();
  await expect(dialog.locator('tbody tr')).toHaveCount(1);
  await dialog.getByRole('button', { name: /筛选人工单价/ }).click();
  const prices = page.getByRole('group', { name: /人工单价.*筛选选项/ });
  await prices.getByRole('checkbox', { name: '（空白）' }).check();
  await prices.getByRole('button', { name: '确定' }).click();
  const price = dialog.getByRole('textbox', { name: '人工单价 2-8℃' });
  await price.pressSequentially('120');
  await expect(price).toBeFocused();
  await expect(price).toHaveValue('120');
  await price.blur();
  await expect(dialog.locator('tbody tr')).toHaveCount(0);
  const adjustment = page.waitForRequest(
    (r) => r.method() === 'PATCH' && r.url().includes('/orders/'),
  );
  await dialog.getByRole('button', { name: '保存', exact: true }).click();
  expect((await adjustment).postDataJSON().segments).toEqual([
    expect.objectContaining({ unit_id: expect.stringContaining('2-8℃'), unit_price: '120' }),
  ]);
  const lines = first.locator('.box-detail tbody tr');
  await expect(
    lines.filter({ hasText: '2-8℃' }).locator('[data-manual-change="unit_price"]'),
  ).toHaveText('单价 ¥120.00');
  await expect(lines.filter({ hasText: '15-25℃' }).locator('[data-manual-change]')).toHaveCount(0);
  await expect(first.locator('.order-cost b')).toHaveText('¥399.00');
});

async function runCartonCase(
  page: Page,
  headers: Record<string, string>,
  scenario: {
    side: string;
    short: string;
    long: string;
    rates: [string, string];
    zones: Record<string, number>;
    offsetLimit?: number;
  },
) {
  const { request } = page;
  const sample = await request.post('/api/v1/orders/sample', { headers });
  expect(sample.ok()).toBeTruthy();
  const [first] = (await sample.json()).orders;
  const rows = Object.entries(scenario.zones).map(([zone_raw, qty]) => ({
    ...first,
    zone_raw,
    qty,
  }));
  const upload = await request.put('/api/v1/orders', { headers, data: { rows } });
  expect(upload.ok()).toBeTruthy();
  const { data, revision, workspace } = await (await request.get('/api/v1/master')).json();
  data.pv = [
    {
      sap_code: first.drug_sap,
      name: first.drug_name,
      temperature: '2-8℃',
      length_mm: scenario.side,
      width_mm: scenario.side,
      height_mm: scenario.side,
    },
  ];
  const boxes = Object.keys(scenario.zones).flatMap((temperature) =>
    ['S', 'L'].map((box_id) => ({ supplier_id: '物流甲', temperature, box_id })),
  );
  data.geo = boxes.map((box) => ({
    ...box,
    inner_l_mm: box.box_id === 'S' ? scenario.short : scenario.long,
    inner_w_mm: '100',
    inner_h_mm: '100',
  }));
  data.quotes = boxes.map((box) => ({
    ...box,
    origin_city: '苏州',
    dest_city: '北京',
    unit_price: scenario.rates[box.box_id === 'S' ? 0 : 1],
    duration_hours: '24',
  }));
  const saved = await request.put('/api/v1/master', {
    headers: { ...headers, 'X-ALDS-Workspace': workspace },
    data: {
      data,
      revision,
      settings:
        scenario.offsetLimit == null
          ? undefined
          : {
              rules: {
                products: { [first.drug_sap]: { weight_g: 12 } },
                boxes: [
                  {
                    supplier: '物流甲',
                    temperature: '2-8℃',
                    box: 'L',
                    max_offset_mm: scenario.offsetLimit,
                  },
                ],
              },
            },
    },
  });
  expect(saved.ok(), await saved.text()).toBeTruthy();
  await page.goto('/order-verification');
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  return page.locator('#order-block-0');
}

test('同一家供应商双箱运费更低时推荐双箱，人工指定单箱须按原价和确切箱数保存', async ({
  page,
  request,
}) => {
  const headers = { 'X-ALDS-Token': (await (await request.get('/api/v1/session')).json()).token };
  try {
    const row = await runCartonCase(page, headers, {
      side: '80',
      short: '100',
      long: '200',
      rates: ['60', '200'],
      zones: { '2-8℃': 2 },
    });
    await expect(row.getByRole('button', { name: /查看箱组/ })).toHaveText('S × 2');
    await expect(row.locator('.order-cost b')).toHaveText('¥120.00');
    await page.getByLabel('全选当前筛选结果').uncheck();
    await page.getByRole('button', { name: '保存勾选' }).click();
    await page.reload();
    await expect(page.locator('.portal-footer')).toContainText('0 / 1');
    await expect(row.getByRole('checkbox', { name: /^发运 / })).not.toBeChecked();
    await page.getByLabel('全选当前筛选结果').check();
    await row.getByRole('button', { name: /展开明细/ }).click();
    await expect(page.locator('.cost-strip b')).toHaveText(['¥120.00', '暂无可比报价']);
    await row.getByRole('button', { name: '调整单价' }).click();
    const dialog = page.getByRole('dialog', { name: /调整订单/ });
    await dialog.getByLabel('箱型 2-8℃').selectOption('L');
    const count = dialog.getByLabel('箱数 2-8℃');
    await count.fill('6');
    await dialog.getByRole('button', { name: '保存', exact: true }).click();
    await expect(dialog.locator('.form-error')).toContainText('1 至 2');
    await count.fill('1');
    await dialog.getByRole('button', { name: '保存', exact: true }).click();
    await expect(row.getByRole('button', { name: /查看箱组/ })).toHaveText('L × 1');
    await expect(row.locator('.order-cost b')).toHaveText('¥200.00');
    await expect(row.locator('.order-cost small')).toContainText('暂无可比报价');
  } finally {
    await request.delete('/api/v1/orders/sample', { headers });
  }
});

test('无可用方案时保留重心偏移原因，按指定两箱复核后可保存、预览及发运', async ({
  page,
  request,
}) => {
  const headers = { 'X-ALDS-Token': (await (await request.get('/api/v1/session')).json()).token };
  try {
    const row = await runCartonCase(page, headers, {
      side: '80',
      short: '100',
      long: '200',
      rates: ['100', '10'],
      zones: { '2-8℃': 2 },
      offsetLimit: 1,
    });
    const ship = row.getByRole('checkbox', { name: /^发运 / });
    await expect(ship).toBeDisabled();
    await expect(ship).not.toBeChecked();
    await row.getByRole('button', { name: /展开明细/ }).click();
    await expect(row.locator('.packing-failures')).toContainText('重心偏移超限');
    await row.getByRole('button', { name: '人工指定' }).click();
    const dialog = page.getByRole('dialog', { name: /调整订单/ });
    await expect(dialog).toContainText('重心偏移超限');
    const preview = dialog.getByRole('button', { name: '预览', exact: true });
    await expect(preview).toBeDisabled();
    await dialog.getByLabel('箱型 2-8℃').selectOption('S');
    await preview.click();
    await expect(dialog.locator('.form-error')).toBeVisible();
    await dialog.getByLabel('箱数 2-8℃').fill('2');
    await preview.click();
    await expect(dialog.locator('.notice')).toContainText('200.00');
    await dialog.getByRole('button', { name: '保存', exact: true }).click();
    await expect(dialog).toHaveCount(0);
    await expect(row.getByRole('button', { name: /查看箱组/ })).toHaveText('S × 2');
    await expect(row.locator('.order-cost b')).toHaveText('¥200.00');
    await expect(ship).toBeEnabled();
    await expect(row.locator('.packing-failures')).toHaveCount(0);
    await ship.check();
    await page.reload();
    await expect(ship).toBeChecked();
    await expect(row.locator('.order-cost b')).toHaveText('¥200.00');
    await row.getByRole('button', { name: '3D 预览' }).click();
    await expect(page.locator('.pv-plan.active')).toContainText('2 箱');
  } finally {
    await request.delete('/api/v1/orders/sample', { headers });
  }
});

test('同票的收货地址与到货时间不一致时能定位隐藏列，更正后立即清除冲突', async ({
  page,
  request,
}) => {
  const headers = { 'X-ALDS-Token': (await (await request.get('/api/v1/session')).json()).token };
  try {
    const [ticket] = (await (await request.post('/api/v1/orders/sample', { headers })).json())
      .orders;
    const rows = ['1', '2'].map((n) => ({
      ...ticket,
      hospital_address: '长街' + n + '号',
      arrival_time: '2026-12-2' + n + ' 12:00',
    }));
    const saved = await request.put('/api/v1/orders', { headers, data: { rows } });
    expect(saved.ok(), await saved.text()).toBeTruthy();
    await page.goto('/order-verification');
    const notice = page.locator('.review-notice');
    await expect(notice).toContainText('同票收货地址不一致');
    await notice.getByRole('button', { name: '展开问题' }).click();
    await expect(notice).toContainText('同票到货时间不一致');
    await notice.getByRole('button', { name: /第 2 行「医院地址」/ }).click();
    await page.getByLabel('第 2 行医院地址', { exact: true }).fill(rows[0].hospital_address);
    await expect(notice).not.toContainText('同票收货地址不一致');
    await notice.getByRole('button', { name: /第 2 行「到货时间」/ }).click();
    await page.getByLabel('第 2 行到货时间', { exact: true }).fill(rows[0].arrival_time);
    await expect(notice).toContainText('订单字段与主数据校验通过');
  } finally {
    await request.delete('/api/v1/orders/sample', { headers });
  }
});

test('混合箱型温区保留原组合，另一温区可同时调整箱型与箱数', async ({ page, request }) => {
  const headers = { 'X-ALDS-Token': (await (await request.get('/api/v1/session')).json()).token };
  try {
    const row = await runCartonCase(page, headers, {
      side: '100',
      short: '125',
      long: '250',
      rates: ['80.005', '100.005'],
      zones: { '2-8℃': 3, '15-25℃': 2 },
    });
    // Mixed zone 180.010 → 180.01, single zone 100.005 → 100.01.
    await expect(row.locator('.order-cost b')).toHaveText('¥280.02');
    await row.getByRole('button', { name: /展开明细/ }).click();
    await row.getByRole('button', { name: '调整箱型和箱数' }).click({ timeout: 2500 });
    const dialog = page.getByRole('dialog', { name: /调整订单/ });
    const cold = dialog.locator('tbody tr').filter({ hasText: '2-8℃' });
    await expect(cold).toContainText('L × 1 / S × 1');
    await expect(cold.locator('input,select')).toHaveCount(0);
    await expect(dialog).toContainText('合同价');
    await expect(dialog.getByLabel(/人工单价/)).toHaveCount(0);
    const preview = dialog.getByRole('button', { name: '预览', exact: true });
    await expect(preview).toBeDisabled();
    await dialog.getByLabel('箱型 15-25℃').selectOption('S');
    await dialog.getByLabel('箱数 15-25℃').fill('2');
    const submission = page.waitForRequest(
      (req) => req.method() === 'POST' && new URL(req.url()).pathname.endsWith('/preview'),
    );
    await preview.click();
    const payload = (await submission).postDataJSON();
    expect(payload.segments).toEqual([
      expect.objectContaining({
        unit_id: expect.stringContaining('15-25℃'),
        box_id: 'S',
        box_count: 2,
        unit_price: null,
      }),
    ]);
    await expect(dialog.locator('.notice')).toContainText('340.02');
    await dialog.getByRole('button', { name: '保存', exact: true }).click();
    await expect(dialog).toHaveCount(0);
    await expect(row.locator('.order-cost b')).toHaveText('¥340.02');
    await expect(row.getByLabel('推荐箱型', { exact: true })).toHaveValue('S');
    await expect(row.getByLabel('箱数', { exact: true })).toHaveValue('2');
    await expect(row.locator('.box-detail tbody tr').filter({ hasText: '2-8℃' })).toContainText(
      'L × 1 / S × 1',
    );
  } finally {
    await request.delete('/api/v1/orders/sample', { headers });
  }
});

test('两家竞价、隐藏市场基准，订单明细省去同箱型报价，发运复核与顶栏一致', async ({ page }) => {
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  const choose = page.getByLabel('选择参选供应商');
  await expect(choose).toContainText('3/3');
  await choose.click();
  await page.getByRole('checkbox', { name: '华冷医药物流' }).uncheck();
  await choose.click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await runSample(page);
  const costs = page.getByLabel('已勾选订单费用');
  await expect(costs.locator(':scope > div')).toHaveText([
    '当前方案费用：¥19,782.96',
    '本轮竞价节省：¥1,489.04',
  ]);
  await page.getByLabel('搜索测算结果').fill('P122');
  const row = page.locator('#order-block-0');
  await row.getByRole('button', { name: /展开明细/ }).click();
  await expect(row.locator('.offer-strip > button')).toHaveCount(2);
  await expect(row.getByText('同箱型报价')).toHaveCount(0);
  await expect(row.locator('.order-cost small')).toHaveText(/省 ¥[\d.]+/);
  await page.getByRole('button', { name: '确认方案并导出报表' }).click();
  const review = page.getByRole('dialog', { name: '确认发运范围' });
  await expect(review).not.toContainText('全库有效报价均价合计 ¥22,597.09');
  await expect(review).toContainText('最低备选价合计 ¥21,272.00');
  await expect(review).not.toContainText('¥2,814.13');
  await expect(review).toContainText('¥1,489.04');
});

test('十件货物自动使用十箱，可手动改成五箱并重新指定十箱', async ({ page, request }) => {
  const headers = { 'X-ALDS-Token': (await (await request.get('/api/v1/session')).json()).token };
  try {
    const row = await runCartonCase(page, headers, {
      side: '80',
      short: '100',
      long: '200',
      rates: ['60', '200'],
      zones: { '2-8℃': 10 },
    });
    await expect(row.getByRole('button', { name: /查看箱组/ })).toHaveText('S × 10');
    await row.getByRole('button', { name: /展开明细/ }).click();
    const input = row.getByLabel('箱数', { exact: true });
    await expect(input).toHaveAttribute('max', '10');
    const adjust = row.getByRole('button', { name: '调整单价' });
    const dialog = page.getByRole('dialog', { name: /调整订单/ });
    for (const [id, count] of [
      ['L', '5'],
      ['S', '10'],
    ]) {
      await adjust.click();
      await dialog.getByLabel('箱型 2-8℃').selectOption(id);
      await dialog.getByLabel('箱数 2-8℃').fill(count);
      await dialog.getByRole('button', { name: '保存', exact: true }).click();
      await expect(dialog).toHaveCount(0);
      await expect(input).toHaveValue(count);
    }
    await row.getByRole('button', { name: '3D 预览' }).click();
    const preview = page.getByRole('dialog', { name: '3D 装箱预览' });
    await expect(preview.locator('.pv-plan.active')).toContainText('10 箱');
    await preview.getByRole('button', { name: '关闭' }).click();
    await page.getByRole('button', { name: '确认方案并导出报表' }).click();
    await expect(page.getByRole('dialog', { name: '确认发运范围' })).toContainText('预约箱数10 箱');
  } finally {
    await request.delete('/api/v1/orders/sample', { headers });
  }
});

test('测算时显示阶段，最高单箱装载率排序在修改保存后保持到手动刷新', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  let release!: () => void;
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  let requests = 0;
  await page.route('**/api/v1/simulations', async (route) => {
    requests++;
    await wait;
    const response = await route.fetch();
    const result = await response.json();
    // Pin two distinct initial peaks, then use the real repriced box on edit.
    for (const order of result.orders) {
      for (const proposal of order.proposals) {
        for (const segment of proposal.segments) {
          segment.peak_box_utilization =
            order.plan_no === 'P101' ? 1 : order.plan_no === 'P102' ? 0.99 : 0.1;
        }
      }
    }
    await route.fulfill({ response, json: result });
  });
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  const dialog = page.getByRole('dialog', { name: '正在执行测算' });
  await expect(dialog.getByRole('progressbar', { name: '测算阶段' })).toHaveAttribute(
    'aria-valuenow',
    '3',
  );
  await expect(dialog.getByRole('status')).toContainText('正在计算装箱方案');
  await expect(dialog.locator('dd').first()).toHaveText('50 票');
  const log = dialog.getByRole('region', { name: '装箱算法' });
  await expect(log.getByRole('listitem')).toHaveCount(1);
  await expect(log.getByRole('button')).toHaveCount(0);
  const frozen = await log.locator('ol').innerText();
  await expect(dialog.locator('time')).toHaveText(/已用 [3-9] 秒/);

  await expect.poll(() => log.locator('ol').innerText()).not.toBe(frozen);
  await expect(log.getByRole('listitem').last()).toContainText(/P1\d\d/);
  await expect(dialog.getByRole('status')).toContainText('正在计算装箱方案');
  await expect(dialog.getByRole('heading', { name: '智能装箱计算中' })).toBeVisible();
  await expect(dialog.locator('.packing-parcel')).toHaveCount(7);
  await expect(dialog.locator('.packing-parcel').first()).toHaveCSS(
    'animation-name',
    'parcel-place',
  );
  const stack = dialog.locator('.packing-stack');
  const placed = await stack.evaluate((svg) => {
    // Every item must stay in its slot after landing, until the stack resets.
    const animations = svg.getAnimations({ subtree: true });
    for (const animation of animations) animation.pause();
    return [2250, 2600].map((time) => {
      for (const animation of animations) animation.currentTime = time;
      return Array.from(svg.querySelectorAll('.packing-parcel'), (node) => {
        const style = getComputedStyle(node);
        return style.opacity === '1' && new DOMMatrixReadOnly(style.transform).isIdentity;
      }).every(Boolean);
    });
  });
  expect(placed).toEqual([true, true]);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await expect(dialog.locator('.packing-parcel').first()).toHaveCSS('animation-name', 'none');
  await page.keyboard.press('Escape');
  await expect(dialog).toBeVisible();
  release();
  const first = page.locator('#order-block-0');
  await expect(first).toBeVisible({ timeout: 20000 });
  await expect(dialog).toHaveCount(0);
  expect(requests).toBe(1);
  const sort = page.getByRole('button', { name: '箱型 / 装载率，按装载率排序', exact: true });
  await expect(page.getByRole('button', { name: '筛选箱型', exact: true })).toBeAttached();
  await sort.click();
  await expect(sort).toHaveAttribute('title', '装载率 · 降序');
  await expect(first).toContainText('P101');
  await sort.click();
  await expect(first).not.toContainText('P101');
  await sort.click();
  await expect(sort).toHaveAttribute('title', '装载率 · 未排序');
  await sort.click();
  await first.getByRole('button', { name: /展开明细/ }).click();
  await first.getByLabel('推荐箱型', { exact: true }).selectOption('BX56');
  const save = page.locator('.ticket-actions').getByRole('button', { name: '保存订单' });
  await expect(save).toBeEnabled();
  await expect(first).toContainText('P101');
  await save.click();
  await expect(first.getByText('已保存', { exact: true })).toBeVisible();
  await expect(first).toContainText('P101');
  await page.getByRole('button', { name: '刷新排序' }).click();
  await expect(first).toContainText('P102');
});

test('重算旧响应不覆盖新搜索，撤销本票保留另存的发运勾选版本', async ({ page }) => {
  await page.route('**/api/v1/simulations', async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: { ...(await response.json()), plan_number: 'TEST-001', selection_version: 1 },
    });
  });
  const versions: number[] = [];
  await page.route('**/selection', async (route) => {
    versions.push(route.request().postDataJSON().version);
    await route.fulfill({ json: { version: versions.length + 1 } });
  });
  const first = await sampleResults(page);
  const search = page.getByLabel('搜索测算结果');
  await page.getByRole('button', { name: '异常优先' }).click();
  await search.fill('P101');
  await first.getByRole('button', { name: /展开明细/ }).click();
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/preview?persist=false', async (route) => {
    const response = await route.fetch();
    await held;
    await route.fulfill({ response });
  });
  await first.getByLabel('推荐箱型', { exact: true }).selectOption('BX56');
  await search.fill('P102');
  await expect(first).toContainText('P102');
  release();
  const undo = page.getByRole('button', { name: '撤销本票修改' });
  await expect(undo).toBeEnabled();
  await expect(first).toContainText('P102');
  const check = page.getByLabel('全选当前筛选结果');
  const save = page.getByRole('button', { name: '保存勾选' });
  await check.uncheck();
  await save.click();
  await expect(save).toHaveCount(0);
  await undo.click();
  await expect(check).not.toBeChecked();
  await check.check();
  await save.click();
  await expect(save).toHaveCount(0);
  expect(versions).toEqual([1, 2]);
});

test('订单筛选支持连续键盘操作，缩窄发运列仍保留控件空间', async ({ page }) => {
  await sampleResults(page);
  const trigger = page.getByRole('button', { name: '订单筛选' });
  await trigger.press('Enter');
  await expect(page.getByLabel('筛选测算结果')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.getByLabel('一票多药')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(trigger).toBeFocused();
  await trigger.press('Enter');
  await page.getByRole('button', { name: '完成', exact: true }).click();
  await expect(trigger).toBeFocused();
  const cell = page.locator('.result-table > thead th').first();
  for (let i = 0; i < 5; i++) await cell.getByRole('separator').press('ArrowLeft');
  expect((await cell.boundingBox())!.width).toBeGreaterThanOrEqual(94);
});

test('同源已确认票自动排除，保留剩余勾选并阻止重新全选已发运票', async ({ page }) => {
  let taken = '';
  await page.route('**/shipment?confirm=false', async (route) => {
    const ids = Object.keys(route.request().postDataJSON().revisions);
    if (!taken) taken = ids[0];
    if (ids.includes(taken))
      return route.fulfill({
        status: 409,
        json: {
          code: 'TICKET_CONFIRMED',
          message: '同源票冲突',
          details: [{ field: 'order_id', row: null, value: taken }],
        },
      });
    await route.continue();
  });
  const row = await sampleResults(page);
  await expect(row).toContainText('已在同源批次确认');
  const check = row.getByRole('checkbox');
  await expect(check).toBeDisabled();
  await expect(check).not.toBeChecked();
  expect((await check.boundingBox())?.width).toBe(16);
  await expect(page.locator('.portal-footer')).toContainText('49 / 50');
  await page.getByLabel('全选当前筛选结果').uncheck();
  await page.getByLabel('全选当前筛选结果').check();
  await expect(check).not.toBeChecked();
  await page.getByRole('button', { name: '保存勾选' }).click();
  await expect(page.getByRole('button', { name: '确认方案并导出报表' })).toBeEnabled();
});
test('重复文件取消不会新建批次，明确新建才执行第二次导入', async ({ page }) => {
  let count = 0;
  await page.route('**/orders/import*', async (route) => {
    count++;
    if (count === 3) return route.fulfill({ json: { imported: 0 } });
    return route.fulfill({
      status: 409,
      json: {
        code: 'DUPLICATE_BATCH',
        message: '已导入相同文件（ORD-TEST）',
        details: [{ field: 'batch', value: 'test' }],
      },
    });
  });
  await page.goto('/data-preparation');
  const input = page.locator('#dispatch-order-upload');
  const file = { name: 'test.csv', mimeType: 'text/csv', buffer: Buffer.from('sample') };
  await input.setInputFiles(file);
  const modal = page.locator('.ant-modal-confirm');
  await expect(modal).toContainText('ORD-TEST');
  await expect(modal.getByText('继续原批次', { exact: true })).toBeVisible();
  await modal.getByRole('button', { name: /取\s*消/ }).click();
  await expect(modal).toHaveCount(0);
  expect(count).toBe(1);
  await input.setInputFiles(file);
  await modal.getByRole('button', { name: '新建批次' }).click();
  await expect.poll(() => count).toBe(3);
});
