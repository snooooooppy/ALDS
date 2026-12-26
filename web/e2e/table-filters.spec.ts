import { expect, test } from '@playwright/test';

test('主数据先筛选再分页，排序保留跨页选中项，编辑后仍能定位原行', async ({ page }) => {
  await page.route('**/api/v1/master', async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.data.pv = Array.from({ length: 26 }, (_, i) => ({
      sap_code: 'FILTER-' + (i + 1),
      name: i < 3 ? '试纸' : '试剂',
      temperature: '2-8℃',
      length_mm: String(26 - i),
      width_mm: '10',
      height_mm: '10',
    }));
    await route.fulfill({ response, json });
  });
  await page.goto('/master-data#pv');
  await page.getByLabel('筛选药品/物料名称', { exact: true }).click();
  const menu = page.getByLabel('药品/物料名称筛选选项');
  await menu.getByLabel('试剂').check();
  await menu.getByText('确定').click();
  await expect(page.locator('.mc-pager')).toContainText('共 23 条记录');
  await page.getByLabel('全选筛选结果').check();
  const sort = page.getByLabel('按长（mm）排序');
  await sort.click();
  await expect(page.locator('.mc-bulk')).toContainText('已选 23 条');
  const first = page.locator('tr.ant-table-row').first();
  const length = first.getByLabel('长（mm） 第26行');
  await expect(length).toHaveValue('1');
  await length.fill('99');
  await expect(length).toBeFocused();
  await length.blur();
  await expect(first.getByLabel('长（mm） 第26行')).toHaveValue('99');
  await sort.click();
  await expect(length).toHaveValue('99');
  await expect(first.getByLabel('物料编码 第26行')).toHaveValue('FILTER-26');
  await page.getByText('清除列筛选和排序').click();
  await expect(page.locator('.mc-pager')).toContainText('共 26 条记录');
  await expect(page.locator('.mc-bulk')).toHaveCount(0);
  await expect(first.getByLabel('物料编码 第1行')).toHaveValue('FILTER-1');
});

test('导入预览可搜索并多选，点空白处应用，保留完整待导入记录', async ({ page }) => {
  await page.goto('/master-data#pv');
  await page.locator('input[type=file]').setInputFiles({
    name: '物料.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(
      [
        '物料编码,药品/物料名称,默认存储温区,长（mm）,宽（mm）,高（mm）',
        ...Array.from({ length: 25 }, (_, i) => 'FILTER-P' + i + ',试剂,2-8℃,90,10,20'),
      ].join('\n'),
    ),
  });
  const drawer = page.getByRole('dialog', { name: '批量导入预览' });
  await drawer.getByLabel('筛选物料编码', { exact: true }).click();
  const menu = drawer.getByLabel('物料编码筛选选项');
  await menu.getByRole('searchbox').fill('p2');
  await menu.getByLabel('FILTER-P22').check();
  await menu.getByLabel('FILTER-P24').check();
  await drawer.getByRole('heading').click();
  await expect(drawer.locator('.mc-pager')).toContainText('共 2 条记录 / 筛选前 25 条');
  await expect(drawer.getByRole('button', { name: '应用到编辑表格（25 条）' })).toBeEnabled();
});

test('操作日志列筛选可命中首批 200 条以外的变更', async ({ page }) => {
  const events = Array.from({ length: 201 }, (_, i) => ({
    created_at: '2026-01-01T01:00:00Z',
    kind: 'pv',
    action: i === 200 ? 'delete' : 'create',
    business_key: 'LOG-' + i,
    source: 'manual',
    before: i === 200 ? { length_mm: '180' } : null,
    after: i === 200 ? null : { length_mm: '120' },
    version: 201 - i,
  }));
  await page.route('**/api/v1/master/logs?*', async (route) => {
    const params = new URL(route.request().url()).searchParams;
    const offset = Number(params.get('offset'));
    const items = events.slice(offset, offset + Number(params.get('limit')));
    await route.fulfill({ json: { total: events.length, items } });
  });
  await page.goto('/master-data#pv');
  await page.getByRole('button', { name: '操作日志' }).click();
  const dialog = page.getByRole('dialog', { name: '操作日志' });
  await dialog.getByLabel('筛选操作', { exact: true }).click();
  const menu = dialog.getByLabel('操作筛选选项');
  await menu.getByLabel('删除').check();
  await menu.getByText('确定').click();
  await expect(dialog.locator('tbody tr')).toHaveCount(1);
  await expect(dialog.locator('tbody')).toContainText('LOG-200');
});

test('保存前保留筛选行位，保存后全选只影响仍在筛选内的行', async ({ page }) => {
  const values = ['留样一', '留样二', '其他'].map((name, i) => ({
    name,
    sap_code: 'FILTER-' + (i + 1),
    temperature: '2-8℃',
    length_mm: '20',
    width_mm: '10',
    height_mm: '30',
  }));
  await page.route('**/api/v1/master', async (route) => {
    const req = route.request();
    if (req.method() === 'PUT') {
      const snapshot = await (await page.request.get('/api/v1/master')).json();
      return route.fulfill({
        json: {
          ...snapshot,
          revision: 'updated',
          data: { ...snapshot.data, pv: req.postDataJSON().data.pv },
        },
      });
    }
    const response = await route.fetch();
    const base = await response.json();
    base.data.pv = values;
    await route.fulfill({ response, json: base });
  });
  await page.goto('/master-data#pv');
  await page.getByRole('searchbox').fill('留样');
  const rows = page.locator('tr.ant-table-row');
  await expect(rows).toHaveCount(2);
  const name = page.getByLabel('药品/物料名称 第1行', { exact: true });
  await name.fill('退出范围');
  await name.blur();
  await expect(rows).toHaveCount(2);
  await page.getByRole('button', { name: /保存全部更改/ }).click();
  await expect(page.getByText(/主数据已保存/)).toBeVisible();
  await expect(rows).toHaveCount(1);
  await expect(page.getByRole('searchbox')).toHaveValue('留样');
  await expect(name).toHaveValue('留样二');
  await page.getByLabel('全选筛选结果').check();
  await expect(page.locator('.mc-bulk')).toContainText('已选 1 条');
  await page.getByLabel('批量修改字段').selectOption('width_mm');
  await page.getByLabel('批量修改值').fill('75');
  await page.getByRole('button', { name: '批量修改' }).click();
  await page
    .locator('.ant-modal-confirm')
    .getByRole('button', { name: /确\s*定/ })
    .click();
  await expect(page.locator('.ant-modal-confirm')).toHaveCount(0);
  await expect(page.getByLabel('宽（mm） 第1行', { exact: true })).toHaveValue('75');
  await page.getByRole('searchbox').clear();
  await expect(rows).toHaveCount(3);
  for (const [i, value] of ['10', '75', '10'].entries())
    await expect(page.getByLabel('宽（mm） 第' + (i + 1) + '行', { exact: true })).toHaveValue(
      value,
    );
});
