import { expect, test, type Locator } from '@playwright/test';
import { runSample } from './runSample';

const height = (cell: Locator) => cell.evaluate((el) => el.getBoundingClientRect().height);
const width = (cell: Locator) => cell.evaluate((el) => el.getBoundingClientRect().width);

async function drag(cell: Locator, delta: number) {
  const grip = cell.locator(':scope > .column-resizer');
  await grip.scrollIntoViewIfNeeded();
  const before = await width(cell);
  const bounds = (await grip.boundingBox())!;
  const x = bounds.x + bounds.width / 2;
  const y = bounds.y + bounds.height / 2;
  const mouse = cell.page().mouse;
  await mouse.move(x, y);
  await mouse.down();
  await mouse.move(x + delta, y, { steps: 4 });
  await mouse.up();
  await expect.poll(async () => Math.abs((await width(cell)) - before - delta)).toBeLessThan(2);
}

test('主数据拖动、键盘微调和双击复原均不改变排序', async ({ page }) => {
  await page.goto('/master-data#pv');
  const cell = page.locator('.mc-table th').filter({ hasText: '物料编码' }).first();
  const first = page.locator('.mc-table tbody tr.ant-table-row').first().locator('td').nth(2);
  const before = await width(cell);
  await drag(cell, 74);
  expect(await width(first)).toBeCloseTo(await width(cell), 0);
  const grip = cell.locator('.column-resizer');
  await grip.press('ArrowLeft');
  await expect.poll(async () => Math.abs((await width(cell)) - before - 58)).toBeLessThan(2);
  await expect(grip).toHaveAttribute('aria-valuenow', String(Math.round(await width(cell))));
  await grip.dblclick();
  await expect.poll(() => width(cell)).toBeCloseTo(before, 0);
  await expect(page.locator('.mc-pager .tf-clear')).toHaveCount(0);
});

test('订单固定表头与数据同步调整，结果表与展开明细独立调整', async ({ page }) => {
  await page.goto('/data-preparation');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  const header = page.locator('.review-grid .ant-table-thead th').filter({ hasText: '方案编号' });
  await drag(header, 60);
  const body = page.locator('.ag-cell[col-id=plan_id]').first();
  await expect.poll(() => width(body)).toBeCloseTo(await width(header), 0);
  await expect(header).not.toHaveAttribute('aria-sort', /ascending|descending/);
  await page.getByRole('grid').hover();
  await page.mouse.wheel(700, 0);
  await expect
    .poll(async () => Math.abs((await body.boundingBox())!.x - (await header.boundingBox())!.x))
    .toBeLessThan(2);
  const reviewHeight = await height(header);
  await runSample(page);
  const outer = page.locator('.result-table > thead th').nth(1);
  expect(await height(outer)).toBeCloseTo(reviewHeight, 0);
  await drag(outer, 62);
  const adjusted = await width(outer);
  await page
    .locator('#order-block-0')
    .getByRole('button', { name: /展开明细/ })
    .click();
  const inner = page.locator('#order-block-0 .box-detail th').first();
  await drag(inner, -40);
  expect(await width(outer)).toBeCloseTo(adjusted, 0);
});
