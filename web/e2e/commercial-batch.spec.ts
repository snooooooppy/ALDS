import { expect, test } from '@playwright/test';

test('商业化按原单核对外箱，锁定后重开并保留主数据快照', async ({ page }) => {
  await page.goto('/commercial/');
  const download = page.waitForEvent('download');
  await page.getByText('下载复核样例').click();
  const path = await (await download).path();
  await page.getByLabel('导入订单文件').setInputFiles({
    name: '上午.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: await (await import('node:fs/promises')).readFile(path!),
  });
  await expect(page.getByText('已读取 2 行', { exact: false })).toBeVisible();
  await expect(page.getByRole('button', { name: '补录同单物料' })).toHaveCount(0);
  const checked = page.getByLabel('已核对原单与完整外箱数');
  await checked.check();
  await page.getByRole('button', { name: '保存草稿并校验' }).click();
  await expect(page.getByText('请核对完整外箱整数及单位')).toBeVisible();
  await expect(page.getByRole('button', { name: '确认并锁定批次' })).toBeDisabled();
  await page.getByLabel('数量', { exact: true }).fill('2');
  await page.getByLabel('单位', { exact: true }).fill('箱');
  await page.getByLabel('修订原因').fill('原件核实为两箱');
  await page.getByLabel('已核实并确认原单差异').check();
  await checked.check();
  await page.getByRole('button', { name: '保存草稿并校验' }).click();
  await expect(page.getByText(/共 2 行 .*2 个收货点/)).toBeVisible();
  page.once('dialog', (d) => d.accept());
  await page.getByRole('button', { name: '确认并锁定批次' }).click();
  await expect(page.getByText('批次已确认', { exact: false })).toBeVisible();
  await page.reload();
  await page.getByRole('button', { name: '历史版本', exact: false }).click();
  await page.getByRole('button', { name: '查看快照', exact: true }).first().click();
  await expect(page.getByLabel('数量', { exact: true })).toBeDisabled();
  await page.getByText('生成冷链车方案').click();
  await expect(page.getByText('当前可行方案 · ¥ 1080.00')).toBeVisible();
  await page.getByText('查看 3D 装车图').click();
  await page.getByLabel('查看装载对象').selectOption({ index: 1 });
  await page.getByText('查看托内明细').click();
  await page.getByLabel('查看装载对象').selectOption({ index: 1 });
  await expect(page.getByText(/原单第 .*DEMO-01/)).toBeVisible();
  await page.getByRole('button', { name: '查看主数据快照', exact: false }).click();
  await expect(page.getByLabel('物料编码 第1行')).toBeDisabled();
  const batches = page.getByRole('button', { name: '发运批次', exact: true });
  await batches.click();
  await page.getByRole('button', { name: '进入调度复核' }).click();
  const delta = page.getByLabel(/整批调价/);
  await delta.fill('-5');
  await page.getByRole('button', { name: '历史版本', exact: false }).click();
  const earlier = page.getByRole('row').filter({ hasText: '历史草稿' }).first();
  page.once('dialog', (dialog) => dialog.dismiss());
  await earlier.getByRole('button', { name: '查看快照' }).click();
  await expect(earlier).toBeVisible();
  await batches.click();
  await expect(delta).toHaveValue('-5');
});

test('商业化示例可试算、重置、退出并恢复原来的未保存批次', async ({ page }) => {
  await page.goto('/commercial/');
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const name = page.getByLabel('批次名称');
  await name.fill('未提交的批次');
  await button('载入示例').click();
  await expect(name).toHaveValue('跨市拼车 · 三点八托');
  await button('前往冷链车试算').click();
  await button('生成冷链车方案').click();
  await expect(page.getByText('当前可行方案 · ¥ 1160.00')).toBeVisible();
  await expect(page.getByText(/1 车 · 8 托 · 64 箱/)).toBeVisible();
  await button('四点分车 · 随车保温').click();
  await button('生成冷链车方案').click();
  await expect(page.getByText(/2 车 · 4 托/)).toBeVisible();
  await button('整单超限 · 13 托拆单审批').click();
  await button('生成冷链车方案').click();
  await button('批准以上拆单并试算').click();
  await expect(page.getByText(/2 车 · 13 托/)).toBeVisible();
  await button('复制为可编辑草稿').click();
  await name.fill('测试副本');
  await button('保存草稿并校验').click();
  await expect(page.getByText(/草稿校验通过/)).toBeVisible();
  await button('重新载入示例').click();
  await expect(name).toHaveValue('跨市拼车 · 三点八托');
  await button('外箱复核 · 待确认').click();
  await expect(button('确认并锁定批次')).toBeDisabled();
  await button('退出示例').click();
  await expect(name).toHaveValue('未提交的批次');
});

test('同一批订单整批比价，默认、推荐与调度选择分开', async ({ page }) => {
  await page.goto('/commercial/');
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  await button('载入示例').click();
  await button('整批比价').click();
  const panel = page.locator('.cost-panel');
  await expect(panel.getByText('推荐冷链车')).toBeVisible();
  await expect(panel.getByText(/整批价差 ¥ 94.00/)).toBeVisible();
  await expect(panel.getByText(/江苏省 C01/)).toBeVisible();
  await panel.locator('summary').filter({ hasText: 'A/101' }).click();
  await expect(panel.getByText(/零担箱内胆/)).toBeVisible();
  await panel.getByLabel('查看装载对象').selectOption({ index: 1 });
  await expect(panel.getByText(/原单第 1 行/)).toBeVisible();
  await panel.getByLabel(/本次调度选择/).selectOption('温控箱');
  await expect(panel.getByText('推荐冷链车')).toBeVisible();
  await button('四点分车 · 随车保温').click();
  await button('整批比价').click();
  await expect(panel.getByText('推荐温控箱')).toBeVisible();
  await expect(panel.getByText('¥ 494.00', { exact: true })).toBeVisible();
  await expect(panel.getByLabel(/本次调度选择/)).toHaveValue('');
  await panel.locator('summary').filter({ hasText: 'B/204' }).click();
  await expect(panel.getByText(/4 外箱 → 40 内包装/)).toBeVisible();
  await button('整单超限 · 13 托拆单审批').click();
  await button('整批比价').click();
  await expect(panel.getByText('仅温控箱可完整计价')).toBeVisible();
  await button('批准以上拆单并试算').click();
  await expect(panel.getByText('推荐冷链车')).toBeVisible();
});

test('调度实托变更、复核保存、导出及历史方案恢复', async ({ page }) => {
  await page.goto('/commercial/');
  const click = async (name: string) => page.getByRole('button', { name, exact: true }).click();
  await click('载入示例');
  await page.getByText('跨市拼车 · 三点八托', { exact: true }).first().waitFor();
  await click('进入调度复核');
  const panel = page.locator('.delivery');
  await expect(panel.getByText('调度总额 ¥ 1160.00')).toBeVisible();
  await click('保存待复核方案');
  await expect(panel.getByText(/已保存 V1/)).toBeVisible();
  await expect(panel.getByRole('link')).toHaveCount(0);
  await panel.getByLabel('实托 1:S01').fill('3');
  await panel.getByLabel(/整批调价/).fill('-10.50');
  await panel.getByLabel('调整原因').fill('示例折扣');
  await click('重新校验并计价');
  await expect(panel.getByText('调度总额 ¥ 1149.50')).toBeVisible();
  await expect(panel.getByText(/9 \/ 12 托位/)).toBeVisible();
  await panel.getByRole('checkbox', { name: /已逐项核对/ }).check();
  await click('确认复核并保存');
  await expect(panel.getByText(/已保存 V2/)).toBeVisible();
  for (const a of ['下载内部原单核对表', '下载 C01 供应商约车表']) {
    const file = page.waitForEvent('download');
    await panel.getByText(a).click();
    expect((await file).suggestedFilename()).toContain('V2.xlsx');
  }
  await page.reload();
  await page.getByLabel('历史方案').selectOption('2');
  await expect(panel.getByText('调度总额 ¥ 1149.50')).toBeVisible();
  await panel.getByLabel('实托 1:S01').fill('22');
  await click('重新校验并计价');
  await expect(panel.getByRole('alert')).toContainText('实托');
  await expect(panel.getByRole('link')).toHaveCount(0);
  await page.getByLabel('历史方案').selectOption('1');
  await expect(panel.getByText('调度总额 ¥ 1160.00')).toBeVisible();
  await panel.getByLabel('运输方式').selectOption('温控箱');
  await expect(panel.getByText('调度总额 ¥ 1254.00')).toBeVisible();
  await panel.getByLabel('承运商 1', { exact: true }).selectOption('C01');
  await click('重新校验并计价');
  await expect(panel.getByText('调度总额 ¥ 1274.00')).toBeVisible();
});

test('D02 汇总行补录后逐来源核对完整外箱总数', async ({ page }) => {
  await page.goto('/commercial/');
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  await button('载入示例').click();
  await button('退出示例').waitFor();
  await button('＋ 新建批次').click();
  const row = {
    页码: 1,
    Site: 'A',
    原单号: '001',
    批号: 'X',
    客户: '示例客户甲',
    完整地址: '苏州市示例路1号',
    物料编码: 'DEMO-01、DEMO-02',
    数量: 6,
    单位: '箱',
  };
  await page.getByLabel('导入订单文件').setInputFiles({
    name: 'D02.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify([row])),
  });
  await expect(page.getByText('已读取 1 行', { exact: false })).toBeVisible();
  const input = (key: string) => page.getByLabel(key, { exact: true });
  const check = page.getByLabel('已核对原单与完整外箱数');
  await input('物料编码').fill('DEMO-01');
  await input('数量').fill('2');
  await check.check();
  await button('补录同单物料').click();
  await input('物料编码').fill('DEMO-02');
  await input('数量').fill('6');
  await input('单位').fill('箱');
  await check.check();
  await button('保存草稿并校验').click();
  await expect(page.getByText(/原单合计 6 箱，明细合计 8 箱/)).toBeVisible();
  await expect(button('确认并锁定批次')).toBeDisabled();
  await page.getByRole('button', { name: /2\. A \/ 001/ }).click();
  await input('数量').fill('4');
  await check.check();
  await button('保存草稿并校验').click();
  await expect(button('确认并锁定批次')).toBeEnabled();
});

test('撤销主数据时只在版本变化后清除原单核对', async ({ page, browser }) => {
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  await page.goto('/commercial/');
  await button('＋ 手工录入').click();
  const checked = page.getByLabel('已核对原单与完整外箱数');
  await checked.check();
  const edit = async () => {
    await button('主数据').click();
    await page.getByLabel('品名 第1行', { exact: true }).fill('临时编辑');
  };
  await edit();
  await button('撤销更改').click();
  await button('发运批次').click();
  await expect(checked).toBeChecked();
  await edit();
  const other = await browser.newPage();
  try {
    await other.goto('/commercial/');
    await other.getByRole('button', { name: '主数据', exact: true }).click();
    await other.getByLabel('品名 第1行', { exact: true }).fill('另一窗口保存的品名');
    await other.getByRole('button', { name: '保存主数据' }).click();
    await expect(other.getByText(/已保存主数据/)).toBeVisible();
  } finally {
    await other.close();
  }
  await button('撤销更改').click();
  await expect(page.getByText(/主数据版本已变化/)).toBeVisible();
  await button('发运批次').click();
  await expect(checked).not.toBeChecked();
  await expect(button('确认并锁定批次')).toBeDisabled();
});

test('手机复核 OCR 汇总清单后可在锁定快照查阅修订原因', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const input = (name: string) => page.getByLabel(name, { exact: true });
  await page.goto('/commercial/');
  await button('载入示例').click();
  await button('＋ 新建批次').click();
  const row = {
    页码: 1,
    Site: 'A',
    原单号: '1',
    批号: 'X',
    客户: '示例客户甲',
    完整地址: '苏州市示例路1号',
    物料编码: '汇总',
    数量: 6,
    单位: '箱',
  };
  await input('导入订单文件').setInputFiles({
    name: 'manual.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify([row])),
  });
  const list = page.getByLabel(/人工物料清单/);
  await list.fill('DEMO-01,DEMO-02');
  for (const [sku, n] of [
    ['DEMO-01', '4'],
    ['DEMO-02', '2'],
  ]) {
    if (sku === 'DEMO-02') await button('补录同单物料').click();
    await expect(list).toHaveValue('DEMO-01,DEMO-02');
    await input('物料编码').fill(sku);
    await input('数量').fill(n);
    await input('单位').fill('箱');
    await input('修订原因').fill('纸质原单清单已核实');
    await input('已核实并确认原单差异').check();
    await input('已核对原单与完整外箱数').check();
  }
  await button('保存草稿并校验').click();
  await expect(button('确认并锁定批次')).toBeEnabled();
  page.once('dialog', (d) => d.accept());
  await button('确认并锁定批次').click();
  await page.getByText(/查看已确认原单/).click();
  await expect(page.getByText('原单修订记录')).toBeVisible();
  await expect(page.getByText(/纸质原单清单已核实/)).toBeVisible();
  await expect(page.getByText(/确认时间/)).toBeVisible();
});

test('随车保温合箱后仍可逐个追溯四行外箱', async ({ page }) => {
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  await page.goto('/commercial/');
  await button('载入示例').click();
  await button('＋ 新建批次').click();
  const rows = Array.from({ length: 4 }, (_, i) => ({
    页码: 1,
    行号: i + 1,
    Site: 'A',
    原单号: 'F01',
    批号: 'LOT1',
    客户: '示例客户甲',
    完整地址: '苏州市示例路1号',
    物料编码: 'DEMO-02',
    数量: 1,
    单位: '箱',
  }));
  await page.getByLabel('导入订单文件').setInputFiles({
    name: 'frozen.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(rows)),
  });
  for (let i = 0; i < 4; i++) {
    if (i) await button('下一行').click();
    await page.getByLabel('已核对原单与完整外箱数').check();
  }
  await button('保存草稿并校验').click();
  page.once('dialog', (d) => d.accept());
  await button('确认并锁定批次').click();
  await button('生成冷链车方案').click();
  await expect(page.getByText('当前可行方案 · ¥ 875.00')).toBeVisible();
  await expect(page.getByText('T01 × 1 · ¥ 25.00')).toBeVisible();
  await button('查看 3D 装车图').click();
  const select = page.getByLabel('查看装载对象');
  await select.selectOption({ index: 1 });
  await button('查看托内明细').click();
  await select.selectOption({ index: 1 });
  await button('查看箱内明细').click();
  for (let i = 1; i <= 4; i++) {
    await select.selectOption('L' + i + '-1');
    await expect(page.getByText('原单第 ' + i + ' 行 · DEMO-02 · 批号 LOT1')).toBeVisible();
    await expect(
      page.locator('.load-inspect').getByText('frozen.json 第1页 第' + i + '行'),
    ).toBeVisible();
  }
});

test('未保存的调度调整在新建、换批次与刷新前提示，保存后不再拦截', async ({ page }) => {
  await page.goto('/commercial/');
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  await button('载入示例').click();
  await button('进入调度复核').click();
  const panel = page.locator('.delivery');
  const actual = panel.getByLabel('实托 1:S01');
  await actual.fill('3');
  const prompts: string[] = [];
  page.on('dialog', async (dialog) => {
    prompts.push(dialog.message());
    await dialog.dismiss();
  });
  const preventsUnload = () =>
    page.evaluate(() => !window.dispatchEvent(new Event('beforeunload', { cancelable: true })));
  expect(await preventsUnload()).toBe(true);
  await button('＋ 新建批次').click();
  await expect(actual).toHaveValue('3');
  await button('重新校验并计价').click();
  await expect(button('保存待复核方案')).toBeVisible();
  await button('四点分车 · 随车保温').click();
  await expect(actual).toHaveValue('3');
  expect(prompts).toHaveLength(2);
  expect(prompts.every((text) => text.includes('调度'))).toBe(true);
  await button('保存待复核方案').click();
  await expect(panel.getByText(/已保存 V1/)).toBeVisible();
  expect(await preventsUnload()).toBe(false);
  await button('＋ 新建批次').click();
  await expect(panel).toHaveCount(0);
  expect(prompts).toHaveLength(2);
});
