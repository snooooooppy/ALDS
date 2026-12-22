import { expect, test, type Page } from '@playwright/test';

function button(page: Page, name: string) {
  return page.getByRole('button', { name, exact: true });
}
async function upload(page: Page, name: string, count = 1) {
  const rows = Array.from({ length: count }, (_, i) => ({
    页码: 1,
    行号: i + 1,
    Site: 'A',
    原单号: name + '-' + i,
    批号: 'LOT',
    客户: i === 1 ? '示例客户乙' : '示例客户甲',
    完整地址: i === 1 ? '南京市示例路2号' : '苏州市示例路1号',
    物料编码: 'DEMO-01',
    数量: 1,
    单位: '箱',
  }));
  await page.getByLabel('导入订单文件').setInputFiles({
    name: name + '.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(rows)),
  });
  await expect(page.getByRole('link', { name: name + '.json' })).toBeVisible();
}
test.beforeEach(async ({ page }) => {
  await page.goto('/commercial/');
});

test('正式调度跨示例载入、重载和退出保留未保存输入', async ({ page }) => {
  await upload(page, 'real', 2);
  await page.getByLabel('已核对原单与完整外箱数').check();
  await button(page, '下一行').click();
  await page.getByLabel('已核对原单与完整外箱数').check();
  await button(page, '保存草稿并校验').click();
  page.once('dialog', (d) => d.accept());
  await button(page, '确认并锁定批次').click();
  await button(page, '生成冷链车方案').click();
  await button(page, '进入调度复核').click();
  const reason = page.getByLabel('调整原因');
  await reason.fill('正式调度待复核');
  await page.getByLabel('实托 1:S01').fill('2');
  await button(page, '载入示例').click();
  await button(page, '整批比价').click();
  await button(page, '进入调度复核').click();
  await expect(reason).toHaveValue('');
  await reason.fill('示例专用');
  await button(page, '重新载入示例').click();
  await button(page, '退出示例').click();
  await expect(reason).toHaveValue('正式调度待复核');
  await expect(page.getByLabel('实托 1:S01')).toHaveValue('2');
});

test('待核对逐行前进并在最后一行显示空状态', async ({ page }) => {
  await upload(page, 'review', 2);
  const filter = page.getByLabel('仅看待核对');
  await filter.check();
  const checked = page.getByLabel('已核对原单与完整外箱数');
  await checked.click();
  await expect(page.locator('.line-list button')).toHaveCount(1);
  await expect(page.getByLabel('原单号', { exact: true })).toHaveValue('review-1');
  await checked.click();
  await expect(page.getByText('没有待核对的明细')).toBeVisible();
  await expect(checked).toHaveCount(0);
  await filter.uncheck();
  await expect(checked).toBeChecked();
  await expect(page.locator('.line-list button')).toHaveCount(2);
});

test('下载错误只属于当前来源', async ({ page }) => {
  await upload(page, 'sourceA');
  await upload(page, 'sourceB');
  await page.route('**/commercial/api/v1/sources/*', (route) => route.fulfill({ status: 503 }), {
    times: 1,
  });
  await page.getByRole('link', { name: 'sourceB.json' }).click();
  await expect(page.getByRole('alert')).toContainText('下载失败');
  await button(page, '上一行').click();
  await expect(page.getByRole('alert')).toHaveCount(0);
  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'sourceA.json' }).click();
  expect((await download).suggestedFilename()).toBe('sourceA.json');
});

test('只移除尚未保存的来源及全部关联明细', async ({ page }) => {
  await upload(page, 'keep');
  await button(page, '保存草稿并校验').click();
  await expect(page.getByText(/草稿已保存/)).toBeVisible();
  const remove = button(page, '移除本文件');
  await expect(remove).toHaveCount(0);
  await upload(page, 'remove', 2);
  await expect(page.getByText(/来源文件 2 \/ 100/)).toBeVisible();
  page.once('dialog', (d) => d.dismiss());
  await remove.click();
  await expect(page.locator('.line-list button')).toHaveCount(3);
  page.once('dialog', (d) => d.accept());
  await remove.click();
  await expect(page.locator('.line-list button')).toHaveCount(1);
  await expect(page.getByRole('link', { name: 'keep.json' })).toBeVisible();
  await expect(remove).toHaveCount(0);
  await button(page, '保存草稿并校验').click();
  await expect(page.getByText(/草稿已保存/)).toBeVisible();
});

test('达到服务端文件上限时点击和拖放都不会上传', async ({ page }) => {
  await page.route('**/commercial/api/v1/workspace', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), max_sources: 1 } });
  });
  await page.reload();
  let uploads = 0;
  page.on('request', (req) => {
    if (req.url().endsWith('/sources')) uploads++;
  });
  await upload(page, 'first');
  await expect(page.getByLabel('导入订单文件')).toBeDisabled();
  const transfer = await page.evaluateHandle(() => {
    const dt = new DataTransfer();
    dt.items.add(new File(['[]'], 'extra.json'));
    return dt;
  });
  await page.locator('label.upload').dispatchEvent('drop', { dataTransfer: transfer });
  await expect(page.getByRole('alert')).toContainText('最多 1 个来源文件');
  expect(uploads).toBe(1);
  page.once('dialog', (d) => d.accept());
  await button(page, '移除本文件').click();
  await expect(page.getByLabel('导入订单文件')).toBeEnabled();
});
