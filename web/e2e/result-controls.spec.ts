import { expect, test, type Page } from '@playwright/test';

async function sampleResults(page: Page) {
  await page.goto('/');
  await page.getByRole('button', { name: '载入示例' }).click();
  await page.getByRole('button', { name: '核对订单明细 →', exact: true }).click();
  await page.getByRole('button', { name: /开始执行测算/ }).click();
  const first = page.locator('#order-block-0');
  await expect(first).toBeVisible({ timeout: 20_000 });
  return first;
}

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
  await first.getByRole('button', { name: '撤销本票修改' }).click();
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

  await adjust.click();
  await price.clear();
  await dialog.getByRole('button', { name: '保存', exact: true }).click();
  await expect(first.locator('.order-cost b')).toHaveText('¥279.00');
  await expect(marker).toHaveCount(0);
  await first.getByRole('combobox', { name: /承运供应商/ }).selectOption('生生物流');
  await expect(marker).toHaveAttribute('data-manual-change', 'supplier_id');
  await page.getByLabel('筛选测算结果').selectOption('modified');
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
  await dialog.getByRole('button', { name: '保存', exact: true }).click();
  const lines = first.locator('.box-detail tbody tr');
  await expect(
    lines.filter({ hasText: '2-8℃' }).locator('[data-manual-change="unit_price"]'),
  ).toHaveText('单价 ¥120.00');
  await expect(lines.filter({ hasText: '15-25℃' }).locator('[data-manual-change]')).toHaveCount(0);
  await expect(first.locator('.order-cost b')).toHaveText('¥399.00');
});
