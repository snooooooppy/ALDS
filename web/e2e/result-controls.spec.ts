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
  await expect(page.locator('.outside-selection')).toContainText('筛选外已选 49 票');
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
  await expect(first.locator('.preview-change')).toContainText('+¥83.70');
  await expect(page.locator('.cost-strip b')).toHaveText(['¥19,866.66', '¥1,405.34']);
  await expect(page.getByRole('button', { name: '确认发运' })).toBeDisabled();
  await first.getByRole('combobox', { name: /承运供应商/ }).selectOption('生生物流');
  await page
    .locator('.ant-modal-confirm')
    .getByRole('button', { name: /取\s*消/ })
    .click();
  await first.getByRole('button', { name: '3D 预览' }).click();
  const packing = page.getByRole('dialog', { name: '3D 装箱预览' });
  await expect(packing).toContainText('调整预览');
  await expect(packing.locator('.pv-plan.active')).toContainText('362.70');
  await packing.getByRole('button', { name: '关闭' }).click();
  await page.getByRole('button', { name: '撤销本票调整' }).click();
  await expect(page.locator('.cost-strip b')).toHaveText(['¥19,782.96', '¥1,489.04']);
  await expect(marker).toHaveCount(0);

  const adjust = first.getByRole('button', { name: /调整单价|人工指定/ });
  await adjust.click();
  const dialog = page.getByRole('dialog', { name: /调整订单/ });
  const price = dialog.getByRole('textbox', { name: /人工单价/ });
  await price.fill('123.45');
  await dialog.getByRole('button', { name: '预览', exact: true }).click();
  await expect(dialog.locator('[data-manual-change="unit_price"]')).toBeVisible();
  await dialog.getByRole('button', { name: '保存本票调整', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(marker).toHaveText('单价 ¥123.45');
  await expect(first.locator('.order-cost b')).toHaveText('¥123.45');
  await expect(first.getByText('含人工价')).toBeVisible();
  await expect(first.locator('.order-cost small')).toHaveText('省 ¥176.55');
  await expect(first.getByText('同箱型报价')).toHaveCount(0);

  await adjust.click();
  await price.clear();
  await dialog.getByRole('button', { name: '保存本票调整', exact: true }).click();
  await expect(first.locator('.order-cost b')).toHaveText('¥279.00');
  await expect(first.getByText('含人工价')).toHaveCount(0);
  await expect(marker).toHaveCount(0);
  await first.getByRole('combobox', { name: /承运供应商/ }).selectOption('生生物流');
  await expect(marker).toHaveAttribute('data-manual-change', 'supplier_id');
  await page.getByRole('button', { name: /保存本票调整/ }).click();
  await page.getByRole('button', { name: '订单筛选' }).click();
  await page.getByLabel('筛选测算结果').selectOption('modified');
  await page.getByRole('button', { name: '查看 1 票', exact: true }).click();
  await expect(page.locator('.packing-filters output')).toHaveText('显示 1 / 50 票');
  await first.getByRole('button', { name: '恢复系统推荐' }).click();
  await page.getByRole('button', { name: '确认恢复' }).click();
  await expect(page.locator('.packing-filters output')).toHaveText('显示 0 / 50 票');
});

test('单温区调整不显示排序筛选，重开草稿保留调价前后金额与差额', async ({ page }) => {
  const first = await sampleResults(page);
  await expect(first.locator('.order-cost b')).toHaveText('¥279.00');
  await first.getByRole('button', { name: /展开明细/ }).click();
  const adjust = first.getByRole('button', { name: '调整单价' });
  await adjust.click();
  const dialog = page.getByRole('dialog', { name: /调整订单/ });
  const fields = dialog.locator('.adjustment-grid.single');
  await expect(fields.locator('tbody tr')).toHaveCount(1);
  await expect(fields.locator('thead button, [role="separator"]')).toHaveCount(0);
  await dialog.getByRole('textbox', { name: /人工单价/ }).fill('123.45');
  await dialog.getByRole('button', { name: '预览', exact: true }).click();
  const preview = dialog.locator('.price-preview');
  await expect(preview.locator('dd')).toHaveText(['¥279.00', '¥123.45', '-¥155.55']);
  await expect(preview).toContainText('未保存');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await adjust.click();
  await expect(preview.locator('dd')).toHaveText(['¥279.00', '¥123.45', '-¥155.55']);
  await expect(preview).toContainText('未保存');
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: '撤销本票调整' }).click();
  await expect(first.locator('.order-cost b')).toHaveText('¥279.00');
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
  await dialog.getByRole('button', { name: '保存本票调整', exact: true }).click();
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
    await page.getByRole('button', { name: '保存发运范围' }).click();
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
    await dialog.getByRole('button', { name: '保存本票调整', exact: true }).click();
    await expect(dialog.locator('.form-error')).toContainText('1 至 2');
    await count.fill('1');
    await dialog.getByRole('button', { name: '保存本票调整', exact: true }).click();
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
    await expect(row.getByText(/重心偏移超限/)).toHaveCount(1);
    await expect(row.locator('.offer-strip > button')).toHaveCount(0);
    const manual = row.getByRole('button', { name: '人工指定' });
    await expect(manual).toHaveCount(1);
    await manual.click();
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
    await dialog.getByRole('button', { name: '保存本票调整', exact: true }).click();
    await expect(dialog).toHaveCount(0);
    await expect(row.getByRole('button', { name: /查看箱组/ })).toHaveText('S × 2');
    await expect(row.locator('.order-cost b')).toHaveText('¥200.00');
    await expect(ship).toBeEnabled();
    await expect(row.locator('.packing-failures')).toHaveCount(0);
    await expect(ship).not.toBeChecked();
    await ship.check();
    await page.getByRole('button', { name: '保存发运范围' }).click();
    await expect(page.getByText('已保存发运范围，共 1 票')).toBeVisible();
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
    const notice = page.locator('.issue-drawer');
    await expect(page.locator('.review-notice')).toContainText('1 票暂缓');
    await page.getByRole('button', { name: '查看问题' }).click();
    await expect(notice).toContainText('同票收货地址不一致');
    await expect(notice).toContainText('同票到货时间不一致');
    await notice.getByRole('button', { name: /第 2 行「医院地址」/ }).click();
    await page.getByLabel('第 2 行医院地址', { exact: true }).fill(rows[0].hospital_address);
    await page.getByRole('button', { name: '查看问题' }).click();
    await expect(notice).not.toContainText('同票收货地址不一致');
    await notice.getByRole('button', { name: /第 2 行「到货时间」/ }).click();
    await page.getByLabel('第 2 行到货时间', { exact: true }).fill(rows[0].arrival_time);
    await expect(page.locator('.review-notice')).toContainText('1 票可测算');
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
    await dialog.getByRole('button', { name: '保存本票调整', exact: true }).click();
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
  await expect(costs.locator('b')).toHaveText(['¥19,782.96', '¥1,489.04']);
  await expect(costs).toContainText('已选 50 票，共 60 箱');
  await expect(costs).toContainText('50 票可比 · 0 票不可比');
  await page.getByLabel('搜索测算结果').fill('P122');
  const row = page.locator('#order-block-0');
  await row.getByRole('button', { name: /展开明细/ }).click();
  await expect(row.locator('.offer-strip > .carrier-offer')).toHaveCount(2);
  await expect(row.getByText('同箱型报价')).toHaveCount(0);
  await expect(row.locator('.order-cost small')).toHaveText(/省 ¥[\d.]+/);
  await page.getByRole('button', { name: '确认发运' }).click();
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
      await dialog.getByRole('button', { name: '保存本票调整', exact: true }).click();
      await expect(dialog).toHaveCount(0);
      await expect(input).toHaveValue(count);
    }
    await row.getByRole('button', { name: '3D 预览' }).click();
    const preview = page.getByRole('dialog', { name: '3D 装箱预览' });
    await expect(preview.locator('.pv-plan.active')).toContainText('10 箱');
    await preview.getByRole('button', { name: '关闭' }).click();
    await page.getByRole('button', { name: '确认发运' }).click();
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
  const message = dialog.locator('.calculation-status [role="status"] + .packing-log');
  await expect(message).toBeVisible();
  await expect(dialog).not.toContainText(/算法示意|算法示例|模拟序号/);
  await expect(message).not.toContainText(/\[\d+\/\d+\]/);
  await expect(dialog).toContainText('本次纳入 50 票，暂缓 0 票');
  const firstMessage = await message.innerText();
  await expect(message).not.toHaveText(firstMessage, { timeout: 4500 });
  await expect(dialog.locator('time')).toHaveText(/已用 [1-9]\d* 秒/);
  await expect(message).toHaveCount(1);
  await expect(message.getByRole('button')).toHaveCount(0);
  await expect(dialog.locator('.calculation-plan')).toHaveText(/P1\d\d/);
  await expect(dialog.locator('.calculation-plan')).toBeInViewport();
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
  await page.setViewportSize({ width: 375, height: 812 });
  await expect(dialog.getByRole('status')).toBeInViewport();
  await expect(message).toBeInViewport();
  expect(await message.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.setViewportSize({ width: 1366, height: 768 });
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
  const save = page.locator('.ticket-actions').getByRole('button', { name: /保存本票调整/ });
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
  await page.route('**/preview?persist=true', async (route) => {
    const response = await route.fetch();
    await held;
    await route.fulfill({ response });
  });
  await first.getByLabel('推荐箱型', { exact: true }).selectOption('BX56');
  await search.fill('P102');
  await expect(first).toContainText('P102');
  release();
  const undo = page.getByRole('button', { name: '撤销本票调整' });
  await expect(undo).toBeEnabled();
  await expect(first).toContainText('P102');
  const check = page.getByLabel('全选当前筛选结果');
  const save = page.getByRole('button', { name: '保存发运范围' });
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

test('首列只勾选，键盘切换半选，订单筛选与可见范围联动', async ({ page }) => {
  const first = await sampleResults(page);
  const trigger = page.getByRole('button', { name: '订单筛选' });
  const cell = page.locator('.result-table > thead th').first();
  const head = cell.getByRole('checkbox');
  const row = first.getByLabel(/^发运 P101/);
  await expect(cell.locator('button, [role="separator"]')).toHaveCount(0);
  const aligned = async (width: number) => {
    await expect(cell).toHaveCSS('width', width + 'px');
    const [a, b] = await Promise.all([head.boundingBox(), row.boundingBox()]);
    expect(a!.width).toBe(16);
    expect(b!.width).toBe(16);
    expect(Math.abs(a!.x + a!.width / 2 - b!.x - b!.width / 2)).toBeLessThanOrEqual(1);
  };
  await aligned(40);
  await expect(head).toBeChecked();
  await row.press('Space');
  await expect(row).not.toBeChecked();
  await expect(head).toHaveJSProperty('indeterminate', true);
  await expect(first.locator('.order-detail')).toHaveCount(0);
  await trigger.press('Enter');
  await expect(page.getByRole('radio', { name: '全部 50' })).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.getByLabel('筛选测算结果')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.getByLabel('一票多药')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(trigger).toBeFocused();
  await trigger.press('Enter');
  await page.getByRole('radio', { name: '未勾选 1' }).check();
  await page.getByRole('button', { name: '查看 1 票', exact: true }).click();
  await expect(trigger).toBeFocused();
  await expect(page.locator('.outside-selection')).toContainText('筛选外已选 49 票');
  await expect(head).toHaveJSProperty('indeterminate', false);
  await expect(head).not.toBeChecked();
  await head.press('Space');
  await expect(head).toBeDisabled();
  await expect(page.locator('.outside-selection')).toContainText('筛选外已选 50 票');
  await page.getByRole('button', { name: '显示全部' }).click();
  await expect(head).toBeChecked();
  await expect(row).toBeChecked();
  await page.setViewportSize({ width: 390, height: 844 });
  await row.uncheck();
  await aligned(44);
  await expect(page.getByRole('button', { name: '保存发运范围' })).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole('button', { name: '确认发运' })).toBeInViewport({ ratio: 1 });
  await page.getByRole('button', { name: '更多操作', exact: true }).click();
  await expect(page.getByRole('menuitem', { name: '展开全部' })).toBeVisible();
  await expect(page.getByRole('menuitem', { name: '返回工作台' })).toBeVisible();
});

test('取消后选回与默认范围一致，筛选外选票参与复核和费用分析', async ({ page }) => {
  const writes: number[][] = [];
  page.on('request', (r) => {
    if (r.url().endsWith('/selection')) writes.push(r.postDataJSON().positions);
  });
  const first = await sampleResults(page);
  await page.getByLabel('搜索测算结果').fill('P101');
  const check = page.getByLabel('全选当前筛选结果');
  await check.uncheck();
  await expect(page.locator('.cost-strip')).toContainText('已选 49 票，共 59 箱');
  await expect(page.locator('.cost-strip b')).toHaveText(['¥19,503.96', '¥1,468.04']);
  await check.check();
  await expect(page.getByRole('button', { name: '保存发运范围' })).toHaveCount(0);
  await expect(page.getByText('默认范围')).toBeVisible();
  await page.getByRole('button', { name: '50 票可比' }).click();
  await expect(page.locator('.quote-comparison tbody tr')).toHaveCount(50);
  await page.keyboard.press('Escape');
  await expect(first).toContainText('P101');
  await page.getByRole('button', { name: '确认发运' }).click();
  const review = page.getByRole('dialog', { name: '确认发运范围' });
  await expect(review.locator('.shipment-totals')).toHaveText(
    '确认发运订单50 票预约箱数60 箱执行总费用¥19,782.96',
  );
  expect(writes).toEqual([]);
  await review.getByRole('button', { name: '返回修改' }).click();
  await check.uncheck();
  await page.getByRole('button', { name: '确认发运' }).click();
  await expect(review.locator('.shipment-totals')).toHaveText(
    '确认发运订单49 票预约箱数59 箱执行总费用¥19,503.96',
  );
  expect(writes).toHaveLength(1);
  expect(writes[0]).toHaveLength(49);
  await expect(review).toContainText('主动未选 · 1 票');
});

test('同一文件再次主动导入不发送查重请求，无续用弹窗', async ({ page, request }) => {
  const headers = { 'X-ALDS-Token': (await (await request.get('/api/v1/session')).json()).token };
  await request.delete('/api/v1/orders/sample', { headers });
  let count = 0;
  await page.route('**/orders/import*', async (route) => {
    count++;
    expect(new URL(route.request().url()).searchParams.has('check_duplicate')).toBeFalsy();
    return route.fulfill({ json: { imported: 0 } });
  });
  await page.goto('/data-preparation');
  const input = page.locator('#dispatch-order-upload');
  const file = { name: 'test.csv', mimeType: 'text/csv', buffer: Buffer.from('sample') };
  await input.setInputFiles(file);
  await expect.poll(() => count).toBe(1);
  await expect(input).toHaveValue('');
  await input.setInputFiles(file);
  await expect.poll(() => count).toBe(2);
  await expect(page.getByText('继续原批次')).toHaveCount(0);
});

test('40 票原单中 37 票可发运、35 票可比，逐票选择和保存基准分开核对', async ({
  page,
  request,
}, info) => {
  const headers = { 'X-ALDS-Token': (await (await request.get('/api/v1/session')).json()).token };
  await page.setViewportSize({ width: 1366, height: 768 });
  try {
    const [template] = (await (await request.post('/api/v1/orders/sample', { headers })).json())
      .orders;
    const rows = Array.from({ length: 40 }, (_, index) =>
      Array.from({ length: index === 39 ? 4 : 2 }, (_, line) => ({
        ...template,
        plan_id: 'T' + String(index + 1).padStart(3, '0'),
        center_sap: String(index + 1).padStart(10, '0'),
        drug_sap: index >= 37 ? '待补录' + index : template.drug_sap,
        drug_name: '合成样例 · 供核对全称的同前缀包装规格药品 ' + String(line + 1).padStart(2, '0'),
        qty: 1,
        hospital_city: index === 0 || index === 1 ? '上海' : '北京',
        hospital_name: '合成收货中心 ' + (index + 1),
        hospital_address: index === 38 && line === 1 ? '合成地址乙' : '合成地址甲',
        arrival_time: index === 39 && line === 1 ? '2026-12-15 11:00' : template.arrival_time,
      })),
    ).flat();
    const uploaded = await request.put('/api/v1/orders', { headers, data: { rows } });
    expect(uploaded.ok(), await uploaded.text()).toBeTruthy();
    const { data, revision, workspace } = await (await request.get('/api/v1/master')).json();
    data.quotes = data.quotes.filter(
      (q: { dest_city: string; supplier_id: string }) =>
        q.dest_city !== '上海' || q.supplier_id === '中集冷云',
    );
    const master = await request.put('/api/v1/master', {
      headers: { ...headers, 'X-ALDS-Workspace': workspace },
      data: { data, revision },
    });
    expect(master.ok(), await master.text()).toBeTruthy();
    const writes: number[][] = [];
    page.on('request', (r) => {
      if (r.url().endsWith('/selection')) writes.push(r.postDataJSON().positions);
    });
    await page.goto('/order-verification');
    await expect(page.locator('.review-summary')).toContainText('37 票可测算');
    await page.getByRole('button', { name: /开始执行测算/ }).click();
    await expect(page.locator('.ant-modal-confirm')).toContainText(
      '共 40 票，37 票可测算，3 票暂缓',
    );
    await page.getByRole('button', { name: '继续测算 37 票' }).click();
    const costs = page.locator('.cost-strip');
    const search = page.getByLabel('搜索测算结果');
    const scope = page.getByLabel('全选当前筛选结果');
    const save = page.getByRole('button', { name: '保存发运范围' });
    const shot = async (label: string) => {
      await page.screenshot({ path: info.outputPath(label + '.png'), animations: 'disabled' });
    };
    // 35 Beijing shipments at 279 with an alternative at 300, plus 2 Shanghai shipments at 186.
    await expect(costs.locator('b')).toHaveText(['¥10,137.00', '¥735.00'], { timeout: 20000 });
    await expect(costs).toContainText('35 票可比 · 2 票不可比');
    await expect(page.locator('.run-info')).toContainText('原单 40 票 · 纳入 37 票 · 暂缓 3 票');
    await shot('initial');
    const first = page.locator('#order-block-0');
    await first.getByRole('button', { name: /展开明细/ }).click();
    const names = first.locator('.drug-trigger');
    await expect(names).toHaveCount(2);
    await names.first().hover();
    await expect(page.locator('.drug-full-name:visible')).toContainText('同前缀包装规格药品 01');
    await page.mouse.move(0, 0);
    await expect(page.locator('.drug-full-name:visible')).toHaveCount(0);
    await names.last().focus();
    await expect(page.locator('.drug-full-name:visible')).toContainText('同前缀包装规格药品 02');
    await page.keyboard.press('Escape');
    await expect(names.last()).toBeFocused();
    await first.getByRole('button', { name: /收起明细/ }).click();
    await search.fill('T001');
    await costs.getByRole('button', { name: '2 票不可比' }).click();
    await expect(page.locator('.quote-comparison tbody tr')).toHaveCount(2);
    await expect(page.locator('.quote-comparison')).toContainText('T002');
    await expect(page.locator('.ant-modal-mask')).toHaveCSS('opacity', '1');
    await shot('unavailable');
    await page.keyboard.press('Escape');
    await scope.uncheck();
    await expect(costs.locator('b')).toHaveText(['¥9,951.00', '¥735.00']);
    await expect(costs).toContainText('35 票可比 · 1 票不可比');
    await shot('without-unavailable');
    await scope.check();
    await expect(save).toHaveCount(0);
    expect(writes).toEqual([]);
    await search.fill('T003');
    await scope.uncheck();
    await expect(costs.locator('b')).toHaveText(['¥9,858.00', '¥714.00']);
    await expect(costs).toContainText('34 票可比 · 2 票不可比');
    await shot('without-comparable');
    await save.click();
    await expect(save).toHaveCount(0);
    await scope.check();
    await expect(page.getByText(/上次保存 36 票/)).toBeVisible();
    await search.fill('T001');
    await scope.uncheck();
    await page.getByRole('button', { name: /发运范围修改，新增 1 票，移出 1 票，未保存/ }).click();
    const delta = page.getByRole('dialog', { name: '发运范围修改' });
    await expect(delta).toContainText('新增 1 票T003');
    await expect(delta).toContainText('移除 1 票T001');
    await expect(delta).toHaveCSS('opacity', '1');
    await expect(page.locator('.ant-modal-mask')).toHaveCSS('opacity', '1');
    await shot('swapped');
    await page.keyboard.press('Escape');
    await page.getByRole('button', { name: '撤销勾选修改' }).click();
    await page.reload();
    await expect(costs.locator('b')).toHaveText(['¥9,858.00', '¥714.00']);
    await expect(page.getByLabel(/^发运 T003/)).not.toBeChecked();
    expect(writes).toEqual([Array.from({ length: 37 }, (_, i) => i + 1).filter((i) => i !== 3)]);
    await page.getByRole('button', { name: '批量勾选', exact: true }).click();
    await page.getByText('清空全部勾选（36 票）').click();
    await expect(costs.locator('b')).toHaveText(['¥0.00', '未选择发运订单']);
    await save.click();
    await expect(save).toHaveCount(0);
    await page.reload();
    await expect(costs).toContainText('已选 0 票，共 0 箱');
    await expect(page.getByRole('button', { name: '确认发运', exact: true })).toBeDisabled();
    expect(writes[1]).toEqual([]);
    await shot('empty');
    await info.attach('selection.json', {
      body: JSON.stringify(writes),
      contentType: 'application/json',
    });
  } finally {
    await request.delete('/api/v1/orders/sample', { headers });
  }
});

test('保存承运商后继续试调，独立勾选还原不清单票，撤销与恢复推荐各守基准', async ({ page }) => {
  const first = await sampleResults(page);
  const second = page.locator('#order-block-1');
  const other = second.getByRole('checkbox').first();
  const supplier = first.getByRole('combobox', { name: /承运供应商/ });
  const original = await supplier.inputValue();
  const saveOrder = page.getByRole('button', { name: /保存本票调整/ });
  const saveRange = page.getByRole('button', { name: '保存发运范围' });
  const restore = first.getByRole('button', { name: '恢复系统推荐' });
  const undo = page.getByRole('button', { name: '撤销本票调整' });
  const confirm = page.getByRole('button', { name: '确认发运', exact: true });
  const costs = first.locator('.order-cost b');
  await expect(costs).toHaveText('¥279.00');
  await supplier.selectOption('生生物流');
  await saveOrder.click();
  await expect(saveOrder).toHaveCount(0);
  await expect(costs).toHaveText('¥300.00');
  await other.uncheck();
  await supplier.selectOption(original);
  await expect(undo).toBeEnabled();
  await other.check();
  await expect(saveRange).toHaveCount(0);
  await expect(costs).toHaveText('¥279.00');
  await expect(confirm).toBeDisabled();
  await expect(second.getByRole('combobox', { name: /承运供应商/ })).toBeDisabled();
  await other.uncheck();
  await undo.click();
  await expect(costs).toHaveText('¥300.00');
  await expect(other).not.toBeChecked();
  await expect(supplier).toHaveValue('生生物流');
  await first.getByRole('button', { name: /展开明细/ }).click();
  await first.getByLabel('推荐箱型', { exact: true }).selectOption('BX56');
  await expect(undo).toBeEnabled();
  await restore.click();
  await page.getByRole('button', { name: '确认恢复' }).click();
  await expect(costs).toHaveText('¥279.00');
  await expect(undo).toHaveCount(0);
  await expect(other).not.toBeChecked();
  await expect(saveRange).toBeEnabled();
  await expect(confirm).toBeEnabled();
});

test('发运范围首存失败保留勾选，再点确认先保存后复核', async ({ page }) => {
  const first = await sampleResults(page);
  const check = first.getByRole('checkbox').first();
  const save = page.getByRole('button', { name: '保存发运范围' });
  const writes: number[][] = [];
  await page.route('**/selection', async (route) => {
    writes.push(route.request().postDataJSON().positions);
    if (writes.length === 1) await route.abort();
    else await route.continue();
  });
  await check.uncheck();
  await save.click();
  await expect(page.locator('.portal-footer [role=alert]')).toBeVisible();
  await expect(check).not.toBeChecked();
  await expect(save).toBeEnabled();
  await page.getByRole('button', { name: '确认发运', exact: true }).click();
  const review = page.getByRole('dialog', { name: '确认发运范围' });
  await expect(review.locator('.shipment-totals')).toHaveText(
    '确认发运订单49 票预约箱数59 箱执行总费用¥19,503.96',
  );
  expect(writes).toHaveLength(2);
  expect(writes[0]).toEqual(writes[1]);
  expect(writes[1]).toHaveLength(49);
  await review.getByRole('button', { name: '返回修改' }).click();
  await expect(check).not.toBeChecked();
  await expect(save).toHaveCount(0);
});

test('锁定响应丢失后查原任务，汇总失败时仍然只读并独立补下文件', async ({ page }) => {
  const first = await sampleResults(page);
  let confirmed = 0;
  await page.route('**/shipment?confirm=true', async (route) => {
    const response = await route.fetch();
    expect(response.ok()).toBeTruthy();
    confirmed++;
    await route.abort();
  });
  await page.route('**/shipment?confirm=false', async (route) => {
    if (confirmed) await route.abort();
    else await route.continue();
  });
  await page.getByRole('button', { name: '确认发运', exact: true }).click();
  await page.getByRole('button', { name: '确认并锁定 50 票' }).click();
  const downloads = page.getByRole('dialog', { name: '下载报表' });
  await expect(downloads).toBeVisible();
  await expect(downloads.getByRole('link', { name: '下载剩余订单' })).toHaveCount(0);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('heading', { name: '已确认的发运方案' })).toBeVisible();
  await expect(page.locator('.result-table > thead th').first()).toHaveText('发运结果');
  await expect(page.getByRole('button', { name: '批量勾选' })).toHaveCount(0);
  await expect(first.getByRole('checkbox')).toHaveCount(0);
  await expect(first.getByRole('combobox')).toHaveCount(0);
  await expect(page.locator('.cost-strip')).toContainText('读取失败');
  await expect(page.locator('.cost-strip')).not.toContainText('¥0.00');
  await page.getByRole('button', { name: '下载报表' }).click();
  const link = downloads.getByRole('link', { name: '下载预约单 Excel' });
  await page.route('**/reports/*/appointment', (route) => route.abort(), { times: 1 });
  await link.click();
  await expect(downloads.getByRole('alert')).toBeVisible();
  const pending = page.waitForEvent('download');
  await link.click();
  const file = await pending;
  expect(file.suggestedFilename()).toContain('供应商发运预约单.xlsx');
  expect(await file.failure()).toBeNull();
  expect(confirmed).toBe(1);
});

test('汇总晚到不覆盖新选择，零节省与负节省按合同备选价显示', async ({ page }) => {
  const first = await sampleResults(page);
  const costs = page.locator('.cost-strip');
  await expect(costs.locator('b')).toHaveText(['¥19,782.96', '¥1,489.04']);
  await page.getByLabel('全选当前筛选结果').uncheck();
  let release!: () => void;
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    '**/shipment?confirm=false',
    async (route) => {
      const response = await route.fetch();
      await wait;
      await route.fulfill({ response });
    },
    { times: 1 },
  );
  const selected = first.getByRole('checkbox').first();
  await selected.check();
  await expect(costs).toContainText('正在汇总');
  await expect(costs).not.toContainText('¥');
  const other = page.locator('#order-block-1').getByRole('checkbox').first();
  await other.check();
  await expect(costs.locator('b')).toHaveText(['¥465.00', '¥35.00']);
  const late = page.waitForResponse('**/shipment?confirm=false');
  release();
  await late;
  await expect(costs.locator('b')).toHaveText(['¥465.00', '¥35.00']);
  await expect(costs).toContainText('已选 2 票，共 2 箱');
  await other.uncheck();
  await expect(costs.locator('b')).toHaveText(['¥279.00', '¥21.00']);
  await first.getByRole('button', { name: /展开明细/ }).click();
  await first.getByRole('button', { name: '调整单价' }).click();
  const dialog = page.getByRole('dialog', { name: /调整订单/ });
  const price = dialog.getByRole('textbox', { name: /人工单价/ });
  await price.fill('300');
  await dialog.getByRole('button', { name: '预览', exact: true }).click();
  await expect(costs.locator('b')).toHaveText(['¥300.00', '¥0.00']);
  await price.fill('310');
  await dialog.getByRole('button', { name: '预览', exact: true }).click();
  await expect(costs.locator('b')).toHaveText(['¥310.00', '-¥10.00']);
  await expect(costs).toContainText('高于备选价');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await selected.uncheck();
  await other.check();
  await expect(costs.locator('b')).toHaveText(['¥186.00', '¥14.00']);
  await expect(costs).not.toContainText('预览');
  await expect(page.getByRole('button', { name: '确认发运', exact: true })).toBeDisabled();
});

test('多票展开后搜索返回保持位置，键盘查看药名、关闭 3D 后恢复焦点', async ({ page }) => {
  await sampleResults(page);
  const list = page.locator('.decision-scroll');
  const first = page.locator('#order-block-4');
  const second = page.locator('#order-block-5');
  await first.getByRole('button', { name: /展开明细/ }).click();
  await second.getByRole('button', { name: /展开明细/ }).click();
  await expect(first.locator('.order-detail')).toBeVisible();
  await expect(second.locator('.order-detail')).toBeVisible();
  const drug = second.locator('.drug-trigger').first();
  await drug.focus();
  await expect(page.locator('.drug-full-name:visible')).toHaveText(await drug.innerText());
  await page.keyboard.press('Escape');
  await expect(drug).toBeFocused();
  const preview = second.getByRole('button', { name: '3D 预览' });
  await preview.click();
  await expect(page.locator('.pv-plan.active')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(preview).toBeFocused();
  const search = page.getByLabel('搜索测算结果');
  const y = await list.evaluate((node) => node.scrollTop);
  expect(y).toBeGreaterThan(0);
  await search.fill('P101');
  await expect(list.getByRole('button', { name: /展开明细/ })).toHaveCount(1);
  await search.clear();
  await expect.poll(() => list.evaluate((node) => node.scrollTop)).toBe(y);
  await expect(first.locator('.order-detail')).toBeVisible();
  await expect(second.locator('.order-detail')).toBeVisible();
  await expect(page.locator('.cost-strip')).toContainText('已选 50 票');
});

test('快捷键按最近操作撤销勾选或单票，保存只处理当前编辑', async ({ page }) => {
  const first = await sampleResults(page);
  const selectionWrites: number[][] = [];
  page.on('request', (request) => {
    if (request.method() === 'PUT' && request.url().endsWith('/selection'))
      selectionWrites.push(request.postDataJSON().positions);
  });
  const second = page.getByLabel(/^发运 P102/);
  const third = page.getByLabel(/^发运 P103/);
  const save = page.getByRole('button', { name: '保存发运范围' });
  const undo = page.getByRole('button', { name: '撤销本票调整' });
  const carrier = first.getByRole('combobox', { name: /承运供应商/ });
  await second.uncheck();
  await carrier.selectOption('生生物流');
  await expect(undo).toBeEnabled();
  await third.uncheck();
  await page.keyboard.press('Control+z');
  await expect(third).toBeChecked();
  await expect(second).not.toBeChecked();
  await expect(undo).toBeEnabled();
  await page.keyboard.press('Control+z');
  await expect(undo).toHaveCount(0);
  await expect(second).not.toBeChecked();
  await carrier.selectOption('生生物流');
  await expect(undo).toBeEnabled();
  await page.keyboard.press('Control+s');
  await expect(undo).toHaveCount(0);
  await expect(save).toBeEnabled();
  expect(selectionWrites).toHaveLength(0);
  await page.keyboard.press('Control+s');
  await expect(save).toHaveCount(0);
  expect(selectionWrites).toHaveLength(1);
  await expect(second).not.toBeChecked();
});

test('分屏下点选报价可保存，筛选外已选票可查，承运商分项和总数一致', async ({ page }, info) => {
  const first = await sampleResults(page);
  await page.setViewportSize({ width: 683, height: 768 });
  const snap = (label: string) =>
    page.screenshot({ animations: 'disabled', path: info.outputPath(label + '.png') });
  const search = page.getByLabel('搜索测算结果');
  const costs = page.locator('.cost-strip');
  const save = page.getByRole('button', { name: /保存本票调整/ });
  const confirm = page.getByRole('button', { name: '确认发运', exact: true });
  const fit = async () => {
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    await expect(confirm).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole('button', { name: '费用分析', exact: true })).toBeInViewport({
      ratio: 1,
    });
    await expect(search).toBeInViewport({ ratio: 1 });
  };
  await search.fill('P101');
  await fit();
  await first.getByRole('button', { name: /展开明细/ }).click();
  await expect(first.locator('.offer-strip > .carrier-offer')).toHaveCount(3);
  await first.getByRole('button', { name: /生生物流.*300/ }).click();
  await expect(costs.locator('b')).toHaveText(['¥19,803.96', '¥1,447.04']);
  await expect(first.getByRole('button', { name: /生生物流.*300/ })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await expect(save).toBeInViewport({ ratio: 1 });
  await fit();
  await snap('split-preview');
  await save.click();
  await expect(save).toHaveCount(0);
  await search.fill('P102');
  await expect(page.locator('.packing-filters output')).toHaveText('显示 1 / 50 票');
  await costs.getByRole('button', { name: '50 票可比' }).click();
  await expect(page.locator('.quote-comparison tbody tr')).toHaveCount(50);
  const saved = page.locator('.quote-comparison tbody tr').filter({ hasText: 'P101' });
  await expect(saved).toContainText('生生物流');
  await expect(saved).toContainText('¥300.00');
  await expect(saved).toContainText('中集冷云');
  await expect(saved).toContainText('¥279.00');
  await expect(saved).toContainText('-¥21.00');
  await expect(page.locator('.ant-modal-mask')).toHaveCSS('opacity', '1');
  await snap('outside-search');
  await page.keyboard.press('Escape');
  await expect(search).toHaveValue('P102');
  await page.getByLabel('全选当前筛选结果').uncheck();
  await expect(costs.locator('b')).toHaveText(['¥19,617.96', '¥1,433.04']);
  await fit();
  await expect(page.getByRole('button', { name: '保存发运范围' })).toBeInViewport({ ratio: 1 });
  await snap('split-dirty');
  await confirm.click();
  const review = page.getByRole('dialog', { name: '确认发运范围' });
  await expect(review.locator('.shipment-totals')).toHaveText(
    '确认发运订单49 票预约箱数59 箱执行总费用¥19,617.96',
  );
  const carriers = review.locator('.shipment-carriers tbody tr');
  await expect(carriers.filter({ hasText: '中集冷云' }).locator('th,td')).toHaveText([
    '中集冷云',
    '48 票',
    '58 箱',
    '¥19,317.96',
  ]);
  await expect(carriers.filter({ hasText: '生生物流' }).locator('th,td')).toHaveText([
    '生生物流',
    '1 票',
    '1 箱',
    '¥300.00',
  ]);
  await expect(review.getByRole('button', { name: '确认并锁定 49 票' })).toBeInViewport({
    ratio: 1,
  });
  await snap('split-review');
  await review.getByRole('button', { name: '返回修改' }).click();
  await expect(search).toHaveValue('P102');
});

test('发运范围已写入但响应和回查同时中断，恢复后只核实原任务', async ({ page }) => {
  const first = await sampleResults(page);
  const check = first.getByRole('checkbox').first();
  const save = page.getByRole('button', { name: '保存发运范围' });
  const verify = page.getByRole('button', { name: '核实发运范围' });
  const confirm = page.getByRole('button', { name: '确认发运', exact: true });
  let writes = 0;
  await page.route('**/selection', async (route) => {
    writes++;
    const result = await route.fetch();
    expect(result.ok()).toBeTruthy();
    await route.abort();
  });
  await page.route('**/api/v1/simulations/*', (route) => route.abort(), { times: 1 });
  await check.uncheck();
  await save.click();
  await expect(verify).toBeEnabled();
  await expect(confirm).toBeDisabled();
  await expect(check).not.toBeChecked();
  await verify.click();
  await expect(verify).toHaveCount(0);
  await expect(save).toHaveCount(0);
  await expect(confirm).toBeEnabled();
  await expect(check).not.toBeChecked();
  expect(writes).toBe(1);
});
