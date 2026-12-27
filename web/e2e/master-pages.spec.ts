import { test, expect } from '@playwright/test';

test('切换主数据页签取消正在读取的预览，旧响应不能覆盖新文件', async ({ page }) => {
  let release!: () => void;
  const delayed = new Promise<void>((resolve) => {
    release = resolve;
  });
  const preview = '**/api/v1/master/pv/preview';
  await page.route(
    preview,
    async (route) => {
      await delayed;
      await route.fulfill({ json: [{ sap_code: 'OLD' }] });
    },
    { times: 1 },
  );
  await page.goto('/master-data#pv');
  const upload = (name: string) =>
    page.locator('input[type=file]').setInputFiles({
      name,
      mimeType: 'text/csv',
      buffer: Buffer.from(
        '物料编码,药品/物料名称,默认存储温区,长（mm）,宽（mm）,高（mm）\nNEW,试剂,2-8℃,90,10,20',
      ),
    });
  const drawer = page.getByRole('dialog', { name: '批量导入预览' });
  try {
    const started = page.waitForRequest(preview);
    await upload('旧文件.csv');
    await started;
    const boxes = page.getByRole('link', { name: /箱型规格/ });
    await boxes.click();
    await expect(boxes).toHaveAttribute('aria-current', 'page');
    await expect(page.getByRole('button', { name: '批量导入 Excel' })).toBeEnabled();
    await expect(drawer).toHaveCount(0);
    const products = page.getByRole('link', { name: /产品包装尺寸/ });
    await products.click();
    await expect(products).toHaveAttribute('aria-current', 'page');
    await upload('新文件.csv');
    await expect(drawer).toContainText('新文件.csv');
  } finally {
    release();
  }
  await expect(drawer.getByLabel('物料编码 第1行')).toHaveValue('NEW');
  await expect(drawer).not.toContainText('旧文件.csv');
});

test('主数据的待修正筛选同时遵守供应商及搜索条件', async ({ page }) => {
  await page.route('**/api/v1/master', async (route) => {
    const response = await route.fetch();
    const snapshot = await response.json();
    const box = {
      supplier_id: 'S1',
      box_id: 'A1',
      inner_l_mm: '-1',
      inner_h_mm: '10',
      inner_w_mm: '20',
      enabled: '1',
      temperature: '2-8℃',
    };
    snapshot.data.geo = [
      box,
      { ...box, supplier_id: 'S2', box_id: 'A2' },
      { ...box, box_id: 'A3', inner_l_mm: '30' },
    ];
    await route.fulfill({ response, json: snapshot });
  });
  await page.goto('/master-data#geo');
  const rows = page.locator('.mc-table tr.ant-table-row');
  await expect(rows).toHaveCount(3);
  await page.getByRole('combobox', { name: '筛选测算状态' }).selectOption('errors');
  await expect(rows).toHaveCount(2);
  await page.getByRole('combobox', { name: '筛选供应商' }).selectOption('S1');
  await expect(rows).toHaveCount(1);
  await expect(rows).toHaveAttribute('data-row-key', 'geo0');
  const search = page.getByRole('searchbox', { name: '搜索' });
  await search.fill('A2');
  await expect(rows).toHaveCount(0);
  await search.fill('a1');
  await expect(rows).toHaveCount(1);
  await page.getByRole('button', { name: '重置', exact: true }).click();
  await expect(rows).toHaveCount(3);
});

test('报价按页读取，跨页更改和删除只提交差异', async ({ page }) => {
  const posted: unknown[] = [];
  const drafts: string[] = [];
  page.on('request', (req) => {
    if (req.url().includes('/drafts')) drafts.push(req.url());
  });
  await page.route('**/api/v1/master', async (route) => {
    const req = route.request();
    if (req.method() === 'GET') return route.continue();
    posted.push(req.postDataJSON());
    await route.fulfill({ status: 409, json: { code: 'STALE_DATA', message: '版本已变化' } });
  });

  const first = page.waitForResponse('**/api/v1/master/page');
  await page.goto('/master-data#quotes');
  expect((await (await first).json()).rows).toHaveLength(20);
  const grid = page.locator('.mc-pager');
  const second = page.waitForResponse(
    (r) => r.url().endsWith('/master/page') && r.request().postDataJSON().page === 1,
  );
  await grid.locator('.ant-pagination-item-2').click();
  expect((await (await second).json()).rows[0].id).toBe('quotes20');
  const price = page.getByLabel('价格（元/箱） 第21行', { exact: true });
  const edited = (await price.inputValue()) === '10' ? '11' : '10';
  await price.fill(edited);
  await grid.locator('.ant-pagination-item-1').click();
  await page.getByLabel('删除第1行', { exact: true }).click();
  await page
    .locator('.ant-modal-confirm')
    .last()
    .getByRole('button', { name: /确\s*定/ })
    .click();
  expect(posted).toEqual([]);
  expect(drafts).toEqual([]);
  await page.getByRole('button', { name: /保存全部更改/ }).click();
  await expect(page.getByText('版本已变化')).toBeVisible();
  expect(posted).toEqual([
    expect.objectContaining({
      data: {},
      quote_changes: {
        added: [],
        edits: { quotes0: null, quotes20: expect.objectContaining({ unit_price: edited }) },
      },
    }),
  ]);
  await expect(page.getByText('已修改 2 条，保存后生效')).toBeVisible();
});

test('跨页签保存定位至第 2 页的问题报价，同时保留箱型输入', async ({ page }) => {
  await page.goto('/master-data#quotes');
  await page.locator('.mc-pager .ant-pagination-item-2').click();
  const price = page.getByLabel('价格（元/箱） 第21行', { exact: true });
  await price.fill('1.12345');
  await page
    .getByRole('link', { name: /箱型规格/ })
    .first()
    .click();
  const box = page.getByLabel('长（mm） 第1行', { exact: true });
  await box.fill('372');
  await page.getByRole('button', { name: /保存全部更改/ }).click();
  await expect(page.getByRole('alert')).toContainText('供应商报价有 1 行需要修正');
  const issue = page.locator('.mc-table input[aria-invalid=true]').first();
  await expect(issue).toHaveValue('1.12345');
  await expect(issue).toBeFocused();
  await page
    .getByRole('link', { name: /箱型规格/ })
    .first()
    .click();
  await expect(box).toHaveValue('372');
});

test('主数据可见区域跨行粘贴、整批撤销和边界保护', async ({ page }) => {
  await page.goto('/master-data#quotes');
  const price = (index: number) =>
    page.getByLabel('价格（元/箱） 第' + index + '行', { exact: true });
  const original = await Promise.all([price(1).inputValue(), price(2).inputValue()]);
  const paste = async (text: string) => {
    await price(1).focus();
    await price(1).evaluate((el, text) => {
      const data = new DataTransfer();
      data.setData('text/plain', text);
      el.dispatchEvent(
        new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data }),
      );
    }, text);
  };
  await paste('167.23\n154.31');
  await expect(price(1)).toHaveValue('167.23');
  await expect(price(2)).toHaveValue('154.31');
  await page.keyboard.press('Control+z');
  await expect(price(1)).toHaveValue(original[0]);
  await expect(price(2)).toHaveValue(original[1]);
  await paste('111\t112\t113');
  await expect(page.getByText(/粘贴超出当前页可见范围/)).toBeVisible();
  await expect(price(1)).toHaveValue(original[0]);
  await page.getByRole('button', { name: '知道了' }).click();
  await expect(page.locator('.ant-modal-confirm')).toHaveCount(0);
  await price(1).focus();
  await page.keyboard.press('Enter');
  await expect(price(2)).toBeFocused();
  await price(2).fill('99.95');
  await page.keyboard.press('Escape');
  await expect(price(2)).toHaveValue(original[1]);
  await page.getByLabel('每页条数', { exact: true }).selectOption('50');
  await expect(price(50)).toBeVisible();
  await page.reload();
  await expect(price(50)).toBeVisible();
  await page.getByRole('button', { name: '恢复默认布局' }).click();
  await expect(price(21)).toHaveCount(0);
});

test('箱型开关、资格、温区引用与跨页撤销保持一致', async ({ page }) => {
  await page.route('**/api/v1/master', async (route) => {
    const response = await route.fetch();
    const snapshot = await response.json();
    const box = {
      supplier_id: 'S1',
      box_id: 'B1',
      inner_l_mm: '100',
      inner_w_mm: '100',
      inner_h_mm: '0',
      enabled: '1',
      temperature: '2-8℃',
    };
    delete snapshot.quote_count;
    snapshot.data = {
      pv: [],
      zones: [
        {
          zone_id: 'cold',
          temperature: '2-8℃',
          low: '2',
          high: '8',
          name: '冷藏',
          enabled: '1',
          note: '',
        },
      ],
      geo: [box, { ...box, box_id: 'B2', inner_h_mm: '200' }],
      quotes: [
        {
          supplier_id: 'S1',
          box_id: 'B1',
          origin_city: '苏州',
          dest_city: '北京',
          unit_price: '1',
          duration_hours: '24',
          temperature: '2-8℃',
        },
      ],
    };
    await route.fulfill({ response, json: snapshot });
  });
  await page.goto('/master-data#geo');
  const row = page.locator('tr[data-row-key=geo0]');
  const toggle = row.getByRole('switch', { name: /S1 B1 2-8℃ 启用状态/ });
  await expect(row).toContainText('待补尺寸');
  await expect(page.locator('th.mc-fixed .column-resizer,th.mc-fixed .tf-column')).toHaveCount(0);
  await page.getByLabel('筛选启用状态', { exact: true }).click();
  const menu = page.getByLabel('启用状态筛选选项');
  await menu.getByLabel('已启用').check();
  await menu.getByText('确定').click();
  await toggle.press('Space');
  await expect(toggle).toHaveText('待停用');
  await expect(row).toContainText('不参与');
  const pending = page.getByRole('combobox', { name: '筛选测算状态' });
  await expect(pending).toHaveCount(0);
  await toggle.press('Space');
  await expect(row).toContainText('待补尺寸');
  await expect(pending).toContainText('待补（1）');
  await expect(page.getByRole('button', { name: /保存全部更改/ })).toBeDisabled();
  const all = page.getByLabel('全选筛选结果');
  await row.getByRole('checkbox').check();
  await expect(all).toHaveJSProperty('indeterminate', true);
  await page.getByLabel('批量修改字段').selectOption('enabled');
  await page.getByLabel('批量修改值').selectOption('0');
  await page.getByRole('button', { name: '批量修改' }).click();
  const prompt = page.locator('.ant-modal-confirm').last();
  await expect(prompt).toContainText('「启用状态」改为「停用」');
  await prompt.getByRole('button', { name: /确\s*定/ }).click();
  await expect(row).toContainText('不参与');
  await expect(page.locator('tr[data-row-key=geo1]')).toContainText('可用');
  await page.getByRole('link', { name: /供应商报价/ }).click();
  await expect(page.locator('.mc-table.quotes')).toContainText('箱型已停用');
  await page.getByLabel('价格（元/箱） 第1行').fill('5');
  await page.getByRole('button', { name: '撤销当前页签' }).click();
  await prompt.getByRole('button', { name: /确\s*定/ }).click();
  await expect(page.getByLabel('价格（元/箱） 第1行')).toHaveValue('1');
  await page.getByRole('link', { name: /运输温区/ }).click();
  const zone = page.locator('.mc-table.zones').getByRole('switch');
  await zone.click();
  await expect(prompt).toContainText('请先解除引用');
  await prompt.getByRole('button', { name: '知道了' }).click();
  await expect(zone).toBeChecked();
  await page.getByRole('link', { name: /箱型规格/ }).click();
  await expect(toggle).not.toBeChecked();
  await page.getByRole('button', { name: '撤销全部更改' }).click();
  await prompt.getByRole('button', { name: /确\s*定/ }).click();
  await expect(toggle).toBeChecked();
  await expect(row).toContainText('待补尺寸');
});
