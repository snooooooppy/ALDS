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
  await expect(first.getByLabel('长（mm） 第25行')).toHaveValue('2');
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
  await expect(drawer.getByRole('button', { name: '导入 25 条记录' })).toBeEnabled();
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
